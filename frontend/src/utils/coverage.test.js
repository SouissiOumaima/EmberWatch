import { describe, expect, it } from 'vitest';
import { bearingDeg, camerasBounds, coverageGrid, distanceM, inCone } from './coverage.js';

const east = { lat: 36.8, lon: 9.0, heading_deg: 90, hfov_deg: 60 };

describe('coverage', () => {
  it('measures distances and bearings', () => {
    expect(distanceM(0, 0, 1, 0)).toBeCloseTo(111195, -2);
    expect(bearingDeg(0, 0, 0, 1)).toBeCloseTo(90, 5);
    expect(bearingDeg(0, 0, -1, 0)).toBeCloseTo(180, 5);
  });
  it('keeps a point inside the cone and the range only', () => {
    expect(inCone(east, 36.8, 9.1, 20000)).toBe(true); // ~9 km east
    expect(inCone(east, 36.8, 8.9, 20000)).toBe(false); // behind
    expect(inCone(east, 36.8, 9.5, 20000)).toBe(false); // ~45 km: out of range
    expect(inCone(east, 36.9, 9.05, 20000)).toBe(false); // ~45° off the axis, outside ±30°
    expect(inCone({ ...east, hfov_deg: 360 }, 36.8, 8.9, 20000)).toBe(true); // full tower
  });
  it('gives the covered share of a grid', () => {
    const bounds = [[36.7, 8.9], [36.9, 9.1]];
    const none = coverageGrid([], bounds, 20000, 10);
    expect(none.cells).toHaveLength(100);
    expect(none.share).toBe(0);
    const full = coverageGrid([{ ...east, hfov_deg: 360 }], bounds, 100000, 10);
    expect(full.share).toBe(1);
    // a 60° cone from the centre sees about 1/6 of the square around it
    const cone = coverageGrid([east], bounds, 100000, 10);
    expect(cone.share).toBeGreaterThan(0.08);
    expect(cone.share).toBeLessThan(0.25);
  });
  it('frames the cameras with a margin', () => {
    expect(camerasBounds([], 1000)).toBeNull();
    const [[s, w], [n, e]] = camerasBounds([east], 11132);
    expect(n - s).toBeCloseTo(0.2, 5);
    expect(e - w).toBeGreaterThan(0.2);
  });
});
