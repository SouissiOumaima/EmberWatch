import { describe, expect, it } from 'vitest';
import { viewPoints } from './mapView.js';

const at = (lat, lon, status = 'PENDING_CONFIRMATION', uncertainty_m = 0) => ({
  status,
  location: { lat, lon, uncertainty_m, method: 'DEM_RAY' },
});
const cameras = [
  { lat: 32.7, lon: -116.8 },
  { lat: 33.1, lon: -117.0 },
];

describe('viewPoints', () => {
  it('follows the pending located alerts, not the whole camera network', () => {
    expect(viewPoints([at(36.7, 10.1), at(36.8, 10.2, 'DISMISSED')], cameras)).toEqual([
      [36.7, 10.1],
      [36.7, 10.1],
    ]);
  });

  it('falls back to decided alerts, then to the cameras', () => {
    expect(viewPoints([at(36.8, 10.2, 'CONFIRMED')], cameras)).toEqual([
      [36.8, 10.2],
      [36.8, 10.2],
    ]);
    expect(viewPoints([], cameras)).toEqual([
      [32.7, -116.8],
      [33.1, -117.0],
    ]);
  });

  it('frames the whole uncertainty circle of a coarse position', () => {
    const [[south, west], [north, east]] = viewPoints([at(34.5, -120, undefined, 10_000)], []);
    expect((north - south) * 111_320).toBeCloseTo(20_000, 0);
    const km = (east - west) * 111_320 * Math.cos((34.5 * Math.PI) / 180);
    expect(km).toBeCloseTo(20_000, 0);
  });
});
