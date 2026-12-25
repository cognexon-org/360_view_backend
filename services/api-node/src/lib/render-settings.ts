import { z } from 'zod';

export const RENDER_MODES = ['STILL', 'PANORAMA', 'WALKTHROUGH', 'DOLLHOUSE', 'TOP_PLAN', 'CLAY', 'DEPTH', 'NORMAL', 'MATERIAL_ID', 'AI'] as const;
export const LIGHTING = ['DAYLIGHT', 'OVERCAST', 'GOLDEN_HOUR', 'EVENING', 'INTERIOR'] as const;
export type RenderMode = (typeof RENDER_MODES)[number];

const settings = z.object({
  width: z.number().int().min(320).max(8192).default(1600),
  height: z.number().int().min(240).max(8192).default(1000),
  /** Studio camera (px,py,pz looking at tx,ty,tz, vertical fov). Omit it and the renderer composes the shot. */
  camera: z.record(z.number()).optional(),
  roomId: z.string().max(200).optional(),
  roomIds: z.array(z.string().max(200)).max(80).optional(),
  viewIndex: z.number().int().min(0).max(5).optional(),
  fovDeg: z.number().min(30).max(110).optional(),
  lighting: z.enum(LIGHTING).optional(),
  exposure: z.number().min(-3).max(3).optional(),
  lampIntensity: z.number().min(0).max(4).optional(),
  sunAzimuthDeg: z.number().min(-360).max(720).optional(),
  staging: z.boolean().optional(),
  curtains: z.boolean().optional(),
  art: z.boolean().optional(),
  downlights: z.boolean().optional(),
  straighten: z.boolean().optional(),
  samples: z.number().int().min(16).max(4096).optional(),
  orbitDeg: z.number().min(-360).max(360).optional(),
  fps: z.number().int().min(12).max(60).optional(),
  /** SHOTS cuts between composed moves per room (default); CONTINUOUS walks door to door. */
  walkStyle: z.enum(['SHOTS', 'CONTINUOUS']).optional(),
  speedMps: z.number().min(0.2).max(2).optional(),
  maxSeconds: z.number().min(3).max(240).optional(),
  timeoutSeconds: z.number().int().min(30).max(21600).optional(),
  // AI pass only. The ComfyUI address is server configuration (COMFYUI_URL): accepting it from a
  // request would let any user make the server call internal hosts.
  stylePrompt: z.string().max(500).optional(),
  negativePrompt: z.string().max(500).optional(),
  denoise: z.number().min(0.1).max(0.95).optional(),
  controlStrength: z.number().min(0).max(2).optional(),
  steps: z.number().int().min(6).max(60).optional(),
  cfg: z.number().min(1).max(15).optional(),
  seed: z.number().int().optional()
});

export const renderRequest = z.object({
  quality: z.enum(['DRAFT', 'PREVIEW', 'FINAL', 'ULTRA']).default('PREVIEW'),
  mode: z.enum(RENDER_MODES).default('STILL'),
  label: z.string().max(120).optional(),
  designOptionId: z.string().optional(),
  beauty: z.string().max(12_000_000).optional(),
  depth: z.string().max(12_000_000).optional(),
  settings: settings.default({ width: 1600, height: 1000 })
});

export const albumRequest = z.object({
  quality: z.enum(['DRAFT', 'PREVIEW', 'FINAL', 'ULTRA']).default('PREVIEW'),
  designOptionId: z.string().optional(),
  roomIds: z.array(z.string().max(200)).min(1).max(40).optional(),
  include: z.array(z.enum(['STILL', 'PANORAMA', 'DOLLHOUSE', 'TOP_PLAN'])).min(1).default(['STILL', 'DOLLHOUSE']),
  settings: settings.default({ width: 1920, height: 1200 })
});

export type RenderRequest = z.infer<typeof renderRequest>;

export function renderFormat(mode: RenderMode, quality: string): string {
  if (mode === 'AI') return 'AI_RENDER_PNG';
  if (mode === 'WALKTHROUGH') return 'WALKTHROUGH_MP4';
  if (mode === 'PANORAMA') return 'PANORAMA_JPG';
  if (mode === 'STILL') return quality === 'FINAL' || quality === 'ULTRA' ? 'RENDER_FINAL_PNG' : 'RENDER_PREVIEW_PNG';
  return `${mode}_PNG`;
}

export function renderExtension(mode: unknown): string {
  return mode === 'WALKTHROUGH' ? 'mp4' : mode === 'PANORAMA' ? 'jpg' : 'png';
}

export function isRenderFormat(format: string): boolean {
  return /^(RENDER_|AI_RENDER|WALKTHROUGH_|PANORAMA_|DOLLHOUSE_|TOP_PLAN_|CLAY_|DEPTH_|NORMAL_|MATERIAL_ID_)/.test(format);
}

export function renderSettings(body: Pick<RenderRequest, 'mode' | 'quality' | 'settings'>): Record<string, unknown> {
  const base = { ...body.settings, quality: body.quality, renderMode: body.mode };
  if (body.mode === 'AI') return { ...base, width: Math.min(body.settings.width, 1024), height: Math.min(body.settings.height, 1024) };
  if (body.mode === 'PANORAMA') return { ...base, height: Math.floor(body.settings.width / 2) };
  return base;
}

/** One request for the whole flat: a still or panorama per room, plus the overview pictures once. */
export function albumShots(model: unknown, body: z.infer<typeof albumRequest>): Array<{ mode: RenderMode; label: string; settings: z.infer<typeof settings> }> {
  const rooms = Array.isArray((model as { rooms?: unknown })?.rooms) ? (model as { rooms: Array<Record<string, unknown>> }).rooms : [];
  const chosen = rooms.filter((room) => !body.roomIds || body.roomIds.includes(String(room.id)));
  const shots: Array<{ mode: RenderMode; label: string; settings: z.infer<typeof settings> }> = [];
  if (body.include.includes('DOLLHOUSE')) shots.push({ mode: 'DOLLHOUSE', label: 'Dollhouse', settings: body.settings });
  if (body.include.includes('TOP_PLAN')) shots.push({ mode: 'TOP_PLAN', label: 'Furnished plan', settings: body.settings });
  for (const room of chosen) {
    const settings = { ...body.settings, camera: undefined, roomId: String(room.id) };
    if (body.include.includes('STILL')) shots.push({ mode: 'STILL', label: String(room.name ?? 'Room'), settings });
    if (body.include.includes('PANORAMA')) shots.push({ mode: 'PANORAMA', label: `${String(room.name ?? 'Room')} 360°`, settings: { ...settings, width: Math.max(4096, settings.width) } });
  }
  return shots;
}
