import { describe, expect, it } from 'vitest';
import { describeLocation, detectorOf, evidenceSrc, formatDistance, formatLatLon, modelsText } from './alertDisplay.js';

describe('evidenceSrc', () => {
  it('keeps URLs and absolute paths', () => {
    expect(evidenceSrc('https://cdn/x.jpg')).toBe('https://cdn/x.jpg');
    expect(evidenceSrc('/frames/x.jpg')).toBe('/frames/x.jpg');
  });

  it('joins file names to the base URL, or returns null without one', () => {
    expect(evidenceSrc('t-1min.jpg', 'http://api/evidence/')).toBe(
      'http://api/evidence/t-1min.jpg',
    );
    expect(evidenceSrc('seq a/t 0.jpg', 'http://api')).toBe('http://api/seq%20a/t%200.jpg');
    expect(evidenceSrc('t0.jpg')).toBeNull();
  });
});

describe('describeLocation', () => {
  it('formats a DEM position with its uncertainty', () => {
    const d = describeLocation({ lat: 36.74213, lon: 10.1284, uncertainty_m: 850, method: 'DEM_RAY' });
    expect(d.text).toBe('36.7421, 10.1284');
    expect(d.uncertainty).toBe('± 850 m');
    expect(d.coarse).toBe(false);
  });

  it('flags the camera-position stub and large uncertainties as coarse', () => {
    const stub = { lat: 32.9, lon: -117.1, uncertainty_m: 10000, method: 'CAMERA_POSITION' };
    expect(describeLocation(stub).coarse).toBe(true);
    expect(describeLocation(stub).uncertainty).toBe('± 10 km');
    expect(describeLocation(null)).toMatchObject({ text: 'Pas encore localisée', coarse: true });
  });

  it('formats distances', () => {
    expect(formatDistance(1200)).toBe('1,2 km');
    expect(formatDistance(undefined)).toBe('inconnue');
  });
});

describe('detectorOf', () => {
  it('names the detector that produced the alert, M3 first', () => {
    expect(detectorOf({ M3: 'st-smoke@1.2', M5: 'locate@0.1' })).toMatchObject({ short: 'M3 temporel', version: 'st-smoke@1.2' });
    expect(detectorOf({ M3: 'm3-lstm-transformer-t5-onnx@0.1' }).short).toBe('M3 temporel');
    const m2 = detectorOf({ M2: 'yolo-smoke-sahi-k2of5@0.1', M5: 'locate (I2)' });
    expect(m2.short).toBe('M2 · YOLO');
    expect(m2.label).toContain('YOLO + SAHI');
    expect(detectorOf(undefined)).toMatchObject({ short: 'non indiqué', version: null });
  });
});

describe('reference model written under the key M3', () => {
  // the worker of member 1 fills the key M3 even without the M3 head: only the value tells
  const reference = { M3: 'baseline-resnet34-onnx@0.1', M5: 'locate@0.1' };
  const temporal = { M3: 'm3-lstm-transformer-t5-onnx@0.1', M5: 'locate@0.1' };

  it('names the reference ResNet-34, never M3', () => {
    const d = detectorOf(reference);
    expect(d.short).toBe('Référence ResNet-34 (1 image)');
    expect(`${d.short} ${d.label}`).not.toMatch(/M3/);
    expect(d.version).toBe('baseline-resnet34-onnx@0.1');
    expect(modelsText(reference)).toBe('Référence ResNet-34 (1 image) : baseline-resnet34-onnx@0.1 · M5 : locate@0.1');
    expect(modelsText(reference)).not.toMatch(/M3/);
  });

  it('names the temporal M3 head when the value is not baseline-', () => {
    expect(detectorOf(temporal).short).toBe('M3 temporel');
    expect(modelsText(temporal, { pair: '=', sep: ' ' })).toBe('M3 temporel=m3-lstm-transformer-t5-onnx@0.1 M5=locate@0.1');
  });
});

describe('formatLatLon', () => {
  it('writes the coordinates with a decimal point on every page', () => {
    expect(formatLatLon(34.56267, -119.95806)).toBe('34.5627, -119.9581');
    expect(formatLatLon(34.56267, -119.95806, 5)).toBe('34.56267, -119.95806');
    expect(describeLocation({ lat: 34.56267, lon: -119.95806, uncertainty_m: 725, method: 'DEM_RAY' }).text).toBe(
      formatLatLon(34.56267, -119.95806),
    );
  });

  it('says a camera-position fallback is ± 10 km by default', () => {
    const d = describeLocation({ lat: 34.5, lon: -120, uncertainty_m: 10000, method: 'CAMERA_POSITION' });
    expect(d.method).toContain('± 10 km');
    expect(d.coarse).toBe(true);
  });
});
