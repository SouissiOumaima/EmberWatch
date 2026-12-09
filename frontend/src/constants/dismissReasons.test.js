import { describe, expect, it } from 'vitest';
import { API_REASON_CODE, DISMISS_REASONS, dismissalPayload } from './dismissReasons.js';

// Draft enum of Decision.reason_code in contracts/openapi.yaml (and backend ReasonCode).
const CONTRACT_REASON_CODES = [
  'CLOUD',
  'FOG_DUST',
  'SUN_GLARE',
  'INDUSTRIAL_STEAM',
  'CONTROLLED_BURN',
  'OTHER',
];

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

  it('maps every reason to a reason_code the API accepts today', () => {
    expect(Object.keys(API_REASON_CODE).sort()).toEqual(DISMISS_REASONS.map((r) => r.code).sort());
    for (const code of Object.values(API_REASON_CODE)) {
      expect(CONTRACT_REASON_CODES).toContain(code);
    }
  });

  it('keeps the exact M4 code in the free-text reason', () => {
    expect(dismissalPayload('haze', '  far ridge ')).toEqual({
      reason_code: 'FOG_DUST',
      reason: 'm4:haze - far ridge',
    });
    expect(dismissalPayload('lens_obstruction')).toEqual({
      reason_code: 'OTHER',
      reason: 'm4:lens_obstruction',
    });
    expect(() => dismissalPayload('rain')).toThrow();
  });
});
