import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';

let server: Server;
const seen: Array<{ url?: string; method?: string; secret?: unknown }> = [];

beforeAll(async () => {
  server = createServer((request, response) => {
    seen.push({ url: request.url, method: request.method, secret: request.headers['x-vision-secret'] });
    request.resume().on('end', () => {
      if (request.url === '/v1/process') setTimeout(() => { response.statusCode = 422; response.end(JSON.stringify({ detail: 'This project has no rooms yet.' })); }, 60);
      else { response.statusCode = request.method === 'DELETE' ? 200 : 404; response.end('{}'); }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  vi.doMock('../../config.js', () => ({ config: { VISION_SERVICE_URL: 'http://127.0.0.1:1', RENDER_SERVICE_URL: url, VISION_SHARED_SECRET: 'shared-secret' } }));
});
afterAll(() => server.close());

describe('vision client', () => {
  it('sends renders to the render service and passes its reason through', async () => {
    const { callVisionService, renderProgress, cancelRender } = await import('../vision-client.js');
    await expect(callVisionService({}, { target: 'render' })).rejects.toThrow('This project has no rooms yet.');
    expect(seen[0]).toMatchObject({ url: '/v1/process', secret: 'shared-secret' });
    expect(await renderProgress('job/1')).toBeNull();
    expect(await cancelRender('job/1')).toBe(true);
    expect(seen[2]).toMatchObject({ method: 'DELETE', url: '/v1/progress/job%2F1' });
  });

  it('gives up after its own timeout', async () => {
    const { callVisionService } = await import('../vision-client.js');
    await expect(callVisionService({}, { target: 'render', timeoutMs: 20 })).rejects.toThrow(/did not answer/);
  });
});
