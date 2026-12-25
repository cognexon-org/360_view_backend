/**
 * How many photos a guided 360 capture may have. The phone picks the number from its lens: 6 to 16 per ring
 * (recommendedRingFrameCount in the Android app). A full sphere is two rings plus the ceiling and the floor.
 * Narrower limits here refused captures from ordinary phones after the photos had already been taken.
 */
const PER_RING = { min: 6, max: 16 };

export type CapturePattern = 'QUICK_CENTRAL_RING' | 'FULL_TWO_RINGS_WITH_CAPS' | 'LEGACY_GUIDED';

export function frameRange(pattern: CapturePattern): { min: number; max: number } {
  if (pattern === 'QUICK_CENTRAL_RING') return PER_RING;
  if (pattern === 'FULL_TWO_RINGS_WITH_CAPS') return { min: PER_RING.min * 2 + 2, max: PER_RING.max * 2 + 2 };
  return { min: 3, max: 80 };
}
