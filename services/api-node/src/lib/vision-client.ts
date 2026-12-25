import { request as httpRequest } from 'node:http';
import { request as httpsRequest } from 'node:https';
import { config } from '../config.js';

type VisionTarget = 'vision' | 'render';
const baseUrl = (target: VisionTarget) => (target === 'render' ? config.RENDER_SERVICE_URL ?? config.VISION_SERVICE_URL : config.VISION_SERVICE_URL);

/**
 * Plain http(s) rather than fetch: Node's fetch aborts any response whose headers take longer than
 * five minutes, whatever the caller's own timeout says, and a final render or walkthrough does.
 */
function call(target: VisionTarget, method: string, path: string, body: unknown, timeoutMs: number): Promise<{ status: number; payload: any }> {
  return new Promise((resolve, reject) => {
    const url = new URL(path, baseUrl(target));
    const data = body === undefined ? undefined : Buffer.from(JSON.stringify(body));
    const send = url.protocol === 'https:' ? httpsRequest : httpRequest;
    const request = send(url, {
      method,
      headers: { 'x-vision-secret': config.VISION_SHARED_SECRET, ...(data ? { 'content-type': 'application/json', 'content-length': data.length } : {}) }
    }, (response) => {
      const chunks: Buffer[] = [];
      response.on('data', (chunk: Buffer) => chunks.push(chunk));
      response.on('error', (error) => { clearTimeout(timer); reject(error); });
      response.on('end', () => {
        clearTimeout(timer);
        let payload: any = {};
        try { payload = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { /* handled by status */ }
        resolve({ status: response.statusCode ?? 500, payload });
      });
    });
    const timer = setTimeout(() => request.destroy(new Error(`Vision service did not answer within ${Math.round(timeoutMs / 60000)} minutes`)), timeoutMs);
    request.on('socket', (socket) => socket.setKeepAlive(true, 30_000));
    request.on('error', (error) => { clearTimeout(timer); reject(error); });
    request.end(data);
  });
}

export function visionErrorMessage(status: number, payload: any): string {
  const detail = typeof payload?.detail === 'string' ? payload.detail : JSON.stringify(payload ?? {});
  return status === 422 && typeof payload?.detail === 'string' ? detail : `Vision service failed (${status}): ${detail}`;
}

export async function callVisionService(body: unknown, options: { target?: VisionTarget; timeoutMs?: number } = {}) {
  const { status, payload } = await call(options.target ?? 'vision', 'POST', '/v1/process', body, options.timeoutMs ?? 15 * 60 * 1000);
  if (status >= 400) throw new Error(visionErrorMessage(status, payload));
  return payload as { success: boolean; output: Record<string, unknown> };
}

export async function renderProgress(jobId: string): Promise<{ progress: number; note?: string } | null> {
  const { status, payload } = await call('render', 'GET', `/v1/progress/${encodeURIComponent(jobId)}`, undefined, 5000);
  return status === 200 ? payload : null;
}

export async function cancelRender(jobId: string): Promise<boolean> {
  const { status } = await call('render', 'DELETE', `/v1/progress/${encodeURIComponent(jobId)}`, undefined, 5000).catch(() => ({ status: 503 }));
  return status === 200;
}

export async function callRegistrationService(body: unknown) {
  const { status, payload } = await call('vision', 'POST', '/v1/register', body, 30_000);
  if (status >= 400) throw new Error(`Registration service failed (${status}): ${JSON.stringify(payload)}`);
  return payload as { transform: Record<string, unknown>; confidence: number; overlap?: number; method: string; diagnostics: Record<string, unknown> };
}
