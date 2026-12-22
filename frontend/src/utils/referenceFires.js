// Note shown on the Whittier 2017 demo alert instead of a "measured error": one sequence, two
// boxes, figures of the M5 chapter (docs/rapport/m5_geolocalisation.md, Whittier test): with the
// dated calibration, the YOLO M2 box of the demo (+240 s) lands 0.67 km from reference point B,
// the tile of the temporal detector (+360 s) 3.6 km from it.
import { distanceM } from './coverage.js';

export const WHITTIER_SEQUENCE = '20170708_Whittier_syp-n-mobo-c';

export const WHITTIER_NOTE =
  'Caméra calibrée sur le relief. Boîte YOLO (+4 min) : 0,67 km du point B (Wikipédia) ; tuile du modèle de ' +
  'référence (ResNet-34), à +6 min : 3,6 km. Une seule séquence : une illustration, pas une mesure de précision.';

// Position of the demo alert those figures describe (M5 chapter: 34.5627, -119.9581, ± 724 m).
export const WHITTIER_DEMO_POSITION = { lat: 34.5627, lon: -119.9581 };
const SAME_POSITION_M = 100;

// The note, only for the alert it describes: another box of the same sequence lands elsewhere,
// and the figures would not hold for it.
export function calibrationNote(alert) {
  const loc = alert?.location;
  if (alert?.sequence_id !== WHITTIER_SEQUENCE || !loc) return null;
  const { lat, lon } = WHITTIER_DEMO_POSITION;
  return distanceM(loc.lat, loc.lon, lat, lon) <= SAME_POSITION_M ? WHITTIER_NOTE : null;
}
