import { describe, expect, it } from 'vitest';
import { DISMISS_REASONS, dismissalPayload } from './dismissReasons.js';

describe('dismissal reasons', () => {
  it('lists the M4 taxonomy once each', () => {
    const codes = DISMISS_REASONS.map((r) => r.code);
    expect(codes).toEqual([
      'cloud',
      'fog_low_cloud',
      'haze',
      'dust',
      'sun_glare',
      'lens_obstruction',
      'industrial_agricultural_smoke',
      'vehicle_dust',
      'other',
    ]);
    expect(new Set(codes).size).toBe(codes.length);
  });

  it('sends the M4 code as reason_code and the comment as reason', () => {
    expect(dismissalPayload('haze', '  far ridge ')).toEqual({
      reason_code: 'haze',
      reason: 'far ridge',
    });
    expect(dismissalPayload('lens_obstruction')).toEqual({ reason_code: 'lens_obstruction' });
    expect(() => dismissalPayload('rain')).toThrow();
    expect(() => dismissalPayload('FOG_DUST')).toThrow(); // former draft code
  });
});
