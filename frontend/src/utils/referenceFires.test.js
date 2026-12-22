import { describe, expect, it } from 'vitest';
import { WHITTIER_NOTE, WHITTIER_SEQUENCE, calibrationNote } from './referenceFires.js';

const demo = { lat: 34.56268056879952, lon: -119.958059587414 };

describe('Whittier calibration note', () => {
  it('is the agreed sentence', () => {
    expect(WHITTIER_NOTE).toBe(
      'Caméra calibrée sur le relief. Boîte YOLO (+4 min) : 0,67 km du point B (Wikipédia) ; tuile du modèle de ' +
        'référence (ResNet-34), à +6 min : 3,6 km. Une seule séquence : une illustration, pas une mesure de précision.',
    );
  });

  it('is shown on the Whittier demo alert only', () => {
    expect(calibrationNote({ sequence_id: WHITTIER_SEQUENCE, location: demo })).toBe(WHITTIER_NOTE);
    expect(calibrationNote({ sequence_id: 'other', location: demo })).toBeNull();
    expect(calibrationNote({ sequence_id: WHITTIER_SEQUENCE, location: null })).toBeNull();
  });

  it('is not shown when the alert lands elsewhere (another box)', () => {
    expect(calibrationNote({ sequence_id: WHITTIER_SEQUENCE, location: { lat: 34.72, lon: -119.96 } })).toBeNull();
  });
});
