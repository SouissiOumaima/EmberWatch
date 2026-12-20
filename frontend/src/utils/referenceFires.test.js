import { describe, expect, it } from 'vitest';
import { formatKm, measuredErrors } from './referenceFires.js';

describe('measured error', () => {
  it('is unknown without a reference position or a location', () => {
    expect(measuredErrors({ sequence_id: 'other', location: { lat: 0, lon: 0 } })).toEqual([]);
    expect(measuredErrors({ sequence_id: '20170708_Whittier_syp-n-mobo-c', location: null })).toEqual([]);
  });

  it('gives the distance to point B then to the CAL FIRE point for Whittier', () => {
    const alert = {
      sequence_id: '20170708_Whittier_syp-n-mobo-c',
      location: { lat: 34.56268056879952, lon: -119.958059587414 },
    };
    const [b, a] = measuredErrors(alert);
    expect(b.label).toContain('point B');
    expect(b.km).toBeCloseTo(0.67, 1);
    expect(a.label).toBe('point CAL FIRE');
    expect(a.km).toBeCloseTo(1.52, 1);
  });

  it('formats in French', () => {
    expect(formatKm(0.6712)).toBe('0,67 km');
    expect(formatKm(11.24)).toBe('11,2 km');
    expect(formatKm(1.5256)).toBe('1,5 km');
  });
});
