import Fastify, { type FastifyError } from 'fastify';
import cors from '@fastify/cors';
import jwt from '@fastify/jwt';
import rateLimit from '@fastify/rate-limit';
import swagger from '@fastify/swagger';
import swaggerUi from '@fastify/swagger-ui';
import { config } from './config.js';
import { prisma } from './lib/prisma.js';
import { followAddress, withAddress } from './lib/public-address.js';
import { redis } from './lib/redis.js';
import { authRoutes } from './routes/auth.js';
import { organizationRoutes } from './routes/organizations.js';
import { propertyRoutes } from './routes/properties.js';
import { captureRoutes } from './routes/captures.js';
import { tourRoutes } from './routes/tours.js';
import { designRoutes } from './routes/design.js';
import { modeBRoutes } from './routes/modeb.js';
import { jobRoutes } from './routes/jobs.js';
import { publicRoutes } from './routes/public.js';
import { progressRoutes } from './routes/progress.js';
import { uploadRoutes } from './routes/uploads.js';

const app = Fastify({ logger: { level: config.LOG_LEVEL } });

app.setReplySerializer((payload) =>
  JSON.stringify(payload, (_key, value) => (typeof value === 'bigint' ? value.toString() : value))
);

await app.register(cors, { origin: true, credentials: true });
await app.register(jwt, { secret: config.JWT_SECRET });
// Rate limiting is keyed per authenticated user, not per IP. Several field
// operators on one office Wi-Fi or behind carrier NAT share a source address,
// so an IP-keyed bucket punished the whole team for one person's upload.
//
// Upload-path routes (presign + complete + job polling) get a much larger
// budget: a single Mode B room legitimately issues hundreds of calls in a
// burst, and throttling those is what produced the 429 seen in the field.
const UPLOAD_PATH = /^\/v1\/captures\/[^/]+\/(uploads|assets)|^\/v2\/captures\/[^/]+\/uploads|^\/v1\/jobs\/|^\/v2\/design-projects\/[^/]+\/renders$|^\/v2\/geometry-jobs\//;

await app.register(rateLimit, {
  max: (request) => (UPLOAD_PATH.test(request.url) ? config.RATE_LIMIT_UPLOAD_MAX : config.RATE_LIMIT_MAX),
  timeWindow: config.RATE_LIMIT_WINDOW,
  keyGenerator: (request) => {
    // This hook runs before the route's own authentication, so request.user is still empty here.
    const token = /^Bearer (.+)$/.exec(request.headers.authorization ?? '')?.[1];
    if (token) { try { return (app.jwt.verify(token) as { userId?: string }).userId ?? request.ip; } catch { /* fall through */ } }
    return request.ip;
  },
  // Never rate-limit health checks; the container orchestrator depends on them.
  allowList: (request) => request.url === '/health' || request.url === '/'
});
await app.register(swagger, {
  openapi: {
    info: { title: 'ProgressionAi / PropertyTour360 API', version: '4.0.3' },
    servers: [{ url: 'http://localhost:3000' }]
  }
});
await app.register(swaggerUi, { routePrefix: '/docs' });

app.decorate('authenticate', async function authenticate(request, reply): Promise<void> {
  try {
    await request.jwtVerify();
  } catch {
    await reply.code(401).send({ error: 'UNAUTHORIZED' });
  }
});

app.get('/', async () => ({
  service: 'ProgressionAi / PropertyTour360 API',
  version: '4.0.3',
  docs: '/docs',
  health: '/health'
}));
app.get('/health', async () => {
  await prisma.$queryRaw`SELECT 1`;
  return { status: 'ok', database: 'ok', redis: redis.status };
});

if (config.LINKS_FOLLOW_REQUEST) {
  // As late as preHandler on purpose: a request body arrives on its own events, which would lose the address.
  app.addHook('preHandler', (request, _reply, done) => withAddress(request.headers, done));
  // Publishing a tour answers with a link made from MINIO_PUBLIC_BASE_URL. tours.ts is one of the protected
  // panorama files, so the link is pointed at the caller's address here instead.
  app.addHook('preSerialization', async (_request, _reply, payload) => {
    if (!payload || typeof payload !== 'object' || !('manifestUrl' in payload)) return payload;
    return { ...payload, manifestUrl: followAddress(payload.manifestUrl, config.MINIO_BUCKET_PUBLIC) };
  });
}

await authRoutes(app);
await organizationRoutes(app);
await propertyRoutes(app);
await captureRoutes(app);
await uploadRoutes(app);
await tourRoutes(app);
await designRoutes(app);
await modeBRoutes(app);
await jobRoutes(app);
await publicRoutes(app);
await progressRoutes(app);

app.setErrorHandler((error: FastifyError, request, reply) => {
  request.log.error(error);
  if (error.statusCode === 429) return reply.code(429).send({ error: 'RATE_LIMITED' });
  return reply.code(error.statusCode && error.statusCode >= 400 ? error.statusCode : 500).send({
    error: 'INTERNAL_ERROR',
    message: process.env.NODE_ENV === 'production' ? 'Unexpected server error' : error.message
  });
});

app.addHook('onClose', async () => {
  await prisma.$disconnect();
  await redis.quit();
});

await app.listen({ host: '0.0.0.0', port: config.API_PORT });
