import { Queue } from 'bullmq';
import { redis } from './redis.js';

/** Captures, geometry and exports: short jobs a person on site is waiting for. */
export const visionQueue = new Queue('vision-jobs', { connection: redis });

/**
 * Rendering has its own lane. A walkthrough can run for an hour, and on the shared queue two of them
 * would stop every panorama stitch and floor plan behind them.
 */
export const renderQueue = new Queue('render-jobs', { connection: redis });

const RENDER_JOBS = new Set(['RENDER_PREVIEW', 'RENDER_FINAL', 'AI_RENDER']);

export function queueFor(type: string, format?: unknown): Queue {
  return RENDER_JOBS.has(type) || format === 'GLB_FULL' ? renderQueue : visionQueue;
}
