import { describe, expect, it } from 'vitest';
import { frameRange } from '../panorama-frames.js';

/** The Android app's formula: 40% overlap, 6 to 16 photos per ring. */
const perRing = (portraitFov: number) => Math.min(16, Math.max(6, Math.ceil(360 / (portraitFov * 0.6))));

describe('photos per 360 capture', () => {
  it('accepts what the app takes with any lens it supports', () => {
    for (let fov = 30; fov <= 130; fov += 1) {
      const ring = perRing(fov);
      const quick = frameRange('QUICK_CENTRAL_RING');
      const full = frameRange('FULL_TWO_RINGS_WITH_CAPS');
      expect(ring >= quick.min && ring <= quick.max, `${fov} degrees, quick: ${ring}`).toBe(true);
      expect(ring * 2 + 2 >= full.min && ring * 2 + 2 <= full.max, `${fov} degrees, full: ${ring * 2 + 2}`).toBe(true);
    }
  });

  it('still refuses counts that no capture has', () => {
    expect(frameRange('QUICK_CENTRAL_RING').max).toBeLessThan(18);
    expect(frameRange('FULL_TWO_RINGS_WITH_CAPS').min).toBeGreaterThan(10);
  });
});
