// Dismissal reasons offered to the operator: the false-alarm taxonomy of M4.
//
// This is the single place to edit if the team changes the list. The codes are the values of
// Decision.reason_code in contracts/openapi.yaml (v1.1) and of ReasonCode in the backend; a
// Python test checks that this list holds the same codes as the backend.

export const DISMISS_REASONS = [
  { code: 'cloud', label: 'Cloud' },
  { code: 'fog_low_cloud', label: 'Fog / low cloud' },
  { code: 'haze', label: 'Haze' },
  { code: 'dust', label: 'Dust' },
  { code: 'sun_glare', label: 'Sun glare' },
  { code: 'lens_obstruction', label: 'Lens obstruction (dirt, drops, insects)' },
  { code: 'industrial_agricultural_smoke', label: 'Industrial or agricultural smoke' },
  { code: 'vehicle_dust', label: 'Vehicle dust' },
  { code: 'other', label: 'Other' },
];

const CODES = new Set(DISMISS_REASONS.map((r) => r.code));

// Body fields of POST /alerts/{id}/decision for a dismissal: the M4 code as reason_code and
// the operator's comment, if any, as reason.
export function dismissalPayload(code, comment = '') {
  if (!CODES.has(code)) {
    throw new Error(`unknown dismissal reason: ${code}`);
  }
  const text = comment.trim();
  return text ? { reason_code: code, reason: text } : { reason_code: code };
}
