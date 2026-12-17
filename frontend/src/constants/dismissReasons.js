// Dismissal reasons offered to the operator: the false-alarm taxonomy of M4.
//
// This is the single place to edit if the team changes the list. The codes are the M4
// proposal; they are not yet in contracts/openapi.yaml, whose Decision.reason_code still has
// the draft enum (CLOUD, FOG_DUST, SUN_GLARE, INDUSTRIAL_STEAM, CONTROLLED_BURN, OTHER).
// Until the contract is updated, API_REASON_CODE maps each M4 code to the closest draft value
// and the exact M4 code is kept at the start of the free-text `reason`, so no information is
// lost. Once the contract uses the M4 codes, make API_REASON_CODE the identity.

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

export const API_REASON_CODE = {
  cloud: 'CLOUD',
  fog_low_cloud: 'FOG_DUST',
  haze: 'FOG_DUST',
  dust: 'FOG_DUST',
  sun_glare: 'SUN_GLARE',
  lens_obstruction: 'OTHER',
  industrial_agricultural_smoke: 'INDUSTRIAL_STEAM',
  vehicle_dust: 'FOG_DUST',
  other: 'OTHER',
};

// Body fields of POST /alerts/{id}/decision for a dismissal.
export function dismissalPayload(code, comment = '') {
  if (!(code in API_REASON_CODE)) {
    throw new Error(`unknown dismissal reason: ${code}`);
  }
  const text = comment.trim();
  return {
    reason_code: API_REASON_CODE[code],
    reason: text ? `m4:${code} - ${text}` : `m4:${code}`,
  };
}
