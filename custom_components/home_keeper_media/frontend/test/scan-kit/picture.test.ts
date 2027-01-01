import * as fc from 'fast-check';
import { expect, it } from 'vitest';
import { fitSize, guideFrame } from '../../src/scan-kit/picture';
import type { Side } from '../../src/scan-kit/types';

const px = fc.integer({ min: 1, max: 5000 });
it('keeps the guide frame in the middle of the picture', async () => {
  await fc.assert(fc.property(px, px, fc.constantFrom<Side>('cover', 'spine', 'back'), (w, h, side) => {
    const cut = guideFrame(w, h, side);
    expect(cut.w).toBeLessThanOrEqual(w * 0.92 + 1e-6);
    expect(cut.h).toBeLessThanOrEqual(h * 0.92 + 1e-6);
    expect(cut.x * 2 + cut.w).toBeCloseTo(w, 4);
    expect(cut.y * 2 + cut.h).toBeCloseTo(h, 4);
    expect(cut.w / cut.h).toBeCloseTo(side === 'spine' ? 0.16 : 0.72, 6);
  }));
});
it('makes a picture smaller, never larger', () => {
  expect(fitSize(4000, 3000, 1280)).toEqual({ width: 1280, height: 960 });
  expect(fitSize(300, 200, 1280)).toEqual({ width: 300, height: 200 });
  expect(fitSize(9000, 1, 1280)).toEqual({ width: 1280, height: 1 });
});
