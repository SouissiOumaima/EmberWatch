// Known fire positions of the FIgLib sequences used to test locate(), copied from
// scripts/geolocation/known_fires.py (member 3): CAL FIRE incident points, and for Whittier 2017
// also point B (Wikipedia), the headline reference of the M5 chapter. An alert of one of these
// sequences can then show its measured error; any other alert shows none (no reference = unknown).
import { distanceM } from './coverage.js';

const CAL_FIRE = 'point CAL FIRE';
const VALLEY = [{ label: CAL_FIRE, lat: 32.765615, lon: -116.692705 }];

export const REFERENCE_FIRES = {
  '20170708_Whittier_syp-n-mobo-c': [
    { label: 'point B (Wikipédia)', lat: 34.567, lon: -119.953 },
    { label: CAL_FIRE, lat: 34.55096, lon: -119.9494 },
  ],
  '20200905_ValleyFire_lp-n-mobo-c': VALLEY,
  '20200905_ValleyFire_pi-w-mobo-c': VALLEY,
  '20200905_ValleyFire_sm-e-mobo-c': VALLEY,
  '20240729_NixonFire_hp-n-mobo-c': [{ label: CAL_FIRE, lat: 33.4773, lon: -116.7805 }],
  '20250610_CahuillaFire_hp-n-mobo-c': [{ label: CAL_FIRE, lat: 33.540872, lon: -116.740299 }],
};

// [{label, km}] between the alert position and each reference point, or [] when unknown.
export function measuredErrors(alert) {
  const refs = REFERENCE_FIRES[alert?.sequence_id];
  const loc = alert?.location;
  if (!refs || !loc) return [];
  return refs.map((r) => ({ label: r.label, km: distanceM(loc.lat, loc.lon, r.lat, r.lon) / 1000 }));
}

export function formatKm(km) {
  return `${km.toFixed(km < 1 ? 2 : 1).replace('.', ',')} km`;
}
