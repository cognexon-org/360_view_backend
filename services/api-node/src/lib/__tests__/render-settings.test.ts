import { describe, expect, it } from 'vitest';
import { albumRequest, albumShots, isRenderFormat, renderExtension, renderFormat, renderRequest, renderSettings, RENDER_MODES } from '../render-settings.js';

const model = { rooms: [{ id: 'a', name: 'Living' }, { id: 'b', name: 'Kitchen' }] };

describe('render settings', () => {
  it('drops a caller-supplied AI server address', () => {
    const body = renderRequest.parse({ mode: 'AI', settings: { width: 800, height: 600, comfyUrl: 'http://169.254.169.254' } });
    expect(JSON.stringify(renderSettings(body))).not.toContain('169.254');
  });

  it('keeps AI passes small and panoramas exactly 2:1', () => {
    expect(renderSettings(renderRequest.parse({ mode: 'AI', settings: { width: 4000, height: 3000 } }))).toMatchObject({ width: 1024, height: 1024 });
    expect(renderSettings(renderRequest.parse({ mode: 'PANORAMA', settings: { width: 4096, height: 999 } }))).toMatchObject({ width: 4096, height: 2048 });
  });

  it('recognises every render format and none of the document exports', () => {
    for (const mode of RENDER_MODES) expect(isRenderFormat(renderFormat(mode, 'FINAL'))).toBe(true);
    for (const format of ['PDF', 'PNG', 'GLB_FULL', 'DXF', 'BOQ_CSV']) expect(isRenderFormat(format)).toBe(false);
    expect(renderExtension('WALKTHROUGH')).toBe('mp4');
  });

  it('plans one album from the current rooms', () => {
    const shots = albumShots(model, albumRequest.parse({ include: ['STILL', 'PANORAMA', 'DOLLHOUSE'] }));
    expect(shots.map((shot) => shot.mode)).toEqual(['DOLLHOUSE', 'STILL', 'PANORAMA', 'STILL', 'PANORAMA']);
    expect(shots[3].settings.roomId).toBe('b');
    expect(albumShots(model, albumRequest.parse({ roomIds: ['b'], include: ['STILL'] }))).toHaveLength(1);
  });

  it('refuses out-of-range sizes and unknown modes', () => {
    expect(() => renderRequest.parse({ settings: { width: 90000, height: 100 } })).toThrow();
    expect(() => renderRequest.parse({ mode: 'NOPE' })).toThrow();
  });
});
