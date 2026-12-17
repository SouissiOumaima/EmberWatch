import { describe, expect, it } from 'vitest';
import { describeLocation, evidenceSrc, formatDistance } from './alertDisplay.js';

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
