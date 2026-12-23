import { describe, expect, it } from 'vitest';
import {
  count,
  alertSummary,
  alertsToCsv,
  bearingName,
  computeStats,
  filterAlerts,
  formatDateTime,
  formatDuration,
  sortByUrgency,
  utcClock,
  utcHourLabel,
} from './platform.js';

const base = {
  alert_id: 'a1',
  camera_id: 'syp-w-mobo-c',
  sequence_id: '20180718_FIRE_syp-w-mobo-c',
  t_first_detection: '2018-07-18T19:03:49Z',
  confidence: 0.42,
  status: 'PENDING_CONFIRMATION',
  location: { lat: 34.5, lon: -119.9, uncertainty_m: 10000, method: 'CAMERA_POSITION' },
};

describe('formatting', () => {
  it('writes UTC dates in French', () => {
    expect(formatDateTime('2018-07-18T19:03:49Z')).toBe('18/07/2018 à 19:03 UTC');
    expect(formatDateTime(null)).toBe('—');
  });
  it('writes durations and directions', () => {
    expect(formatDuration(42_000)).toBe('42 s');
    expect(formatDuration(125_000)).toBe('2 min 05 s');
    expect(bearingName(212)).toBe('sud-ouest');
    expect(bearingName(359)).toBe('nord');
    expect(bearingName(null)).toBeNull();
  });
});

describe('rule-based summary', () => {
  it('says when the position is only the camera position', () => {
    expect(alertSummary(base)).toBe(
      'Fumée probable détectée par la caméra syp-w-mobo-c le 18/07/2018 à 19:03 UTC, avec une ' +
        'confiance de 42 %, position approximative : celle de la caméra, à ± 10 km. Alerte en ' +
        'attente de décision.',
    );
  });
  it('adds the direction and a terrain position when known', () => {
    const s = alertSummary({
      ...base,
      bearing_deg: 212.4,
      status: 'CONFIRMED',
      location: { lat: 36.7, lon: 10.1, uncertainty_m: 850, method: 'DEM_RAY' },
    });
    expect(s).toContain('en direction du sud-ouest (azimut 212°)');
    expect(s).toContain('position estimée à ± 850 m');
    expect(s).toContain('confirmée par un opérateur');
  });
});

describe('urgency, filters and CSV', () => {
  const alerts = [
    { ...base, alert_id: 'old', status: 'DISMISSED', t_first_detection: '2020-01-01T00:00:00Z' },
    { ...base, alert_id: 'low', confidence: 0.3 },
    { ...base, alert_id: 'high', confidence: 0.9, camera_id: 'rm-w-mobo-c' },
  ];
  it('puts pending alerts first, most confident first', () => {
    expect(sortByUrgency(alerts).map((a) => a.alert_id)).toEqual(['high', 'low', 'old']);
  });
  it('filters by status, camera, confidence, date and text', () => {
    expect(filterAlerts(alerts, { status: 'DISMISSED' }).map((a) => a.alert_id)).toEqual(['old']);
    expect(filterAlerts(alerts, { camera: 'rm-w-mobo-c' })).toHaveLength(1);
    expect(filterAlerts(alerts, { minConfidence: 0.5 })).toHaveLength(1);
    expect(filterAlerts(alerts, { from: '2019-01-01' })).toHaveLength(1);
    expect(filterAlerts(alerts, { query: 'RM-W' })).toHaveLength(1);
    expect(filterAlerts(alerts, { query: 'rejetée' })).toHaveLength(1);
  });
  it('exports a semicolon CSV with a header and quotes when needed', () => {
    const csv = alertsToCsv([{ ...base, sequence_id: 'a;b' }]).split('\n');
    expect(csv[0].split(';')[0]).toBe('alert_id');
    expect(csv[1]).toContain('"a;b"');
    expect(csv[1]).toContain('En attente');
    expect(csv[0].split(';').at(-1)).toBe('modeles');
    expect(alertsToCsv([{ ...base, models: { M2: 'yolo@0.1', M5: 'locate' } }])).toContain('M2=yolo@0.1 M5=locate');
  });
});

describe('statistics', () => {
  it('counts statuses, reasons, delays and dismissals per camera', () => {
    const alerts = [
      { ...base, alert_id: '1', status: 'CONFIRMED' },
      { ...base, alert_id: '2', status: 'DISMISSED' },
      { ...base, alert_id: '3', status: 'DISMISSED', t_first_detection: '2018-07-19T00:00:00Z' },
      { ...base, alert_id: '4' },
    ];
    const decisions = [
      { decision: 'CONFIRM', camera_id: 'syp-w-mobo-c', received_at: '2026-01-01T00:00:00Z', decided_at: '2026-01-01T00:01:00Z' },
      { decision: 'DISMISS', reason_code: 'haze', camera_id: 'syp-w-mobo-c', received_at: '2026-01-01T00:00:00Z', decided_at: '2026-01-01T00:03:00Z' },
      { decision: 'DISMISS', reason_code: 'haze', camera_id: 'rm-w-mobo-c', received_at: null, decided_at: '2026-01-01T00:03:00Z' },
    ]; // prettier-ignore
    const s = computeStats(alerts, decisions);
    expect(s.byStatus).toEqual({ PENDING_CONFIRMATION: 1, CONFIRMED: 1, DISMISSED: 2 });
    expect(s.confirmationRate).toBeCloseTo(1 / 3);
    expect(s.perDay).toEqual([
      ['2018-07-18', 3],
      ['2018-07-19', 1],
    ]);
    expect(s.reasons).toEqual([['haze', 'Brume', 2]]);
    expect(s.dismissedPerCamera).toEqual([
      ['syp-w-mobo-c', 1],
      ['rm-w-mobo-c', 1],
    ]);
    expect(s.meanDecisionDelayMs).toBe(120_000);
    expect(s.decisionsWithDelay).toBe(2);
  });
  it('gives no rate and no delay without decisions', () => {
    const s = computeStats([base], []);
    expect(s.confirmationRate).toBeNull();
    expect(s.meanDecisionDelayMs).toBeNull();
  });
});

describe('utcHourLabel', () => {
  it('gives the hour in UTC, whatever the time zone of the PC', () => {
    expect(utcHourLabel('2026-12-22T12:00:00Z')).toBe('12 h UTC');
    expect(utcHourLabel('2026-12-22T14:00:00+02:00')).toBe('12 h UTC');
    expect(utcHourLabel('2026-12-22T03:00:00Z')).toBe('03 h UTC');
  });
});

describe('utcClock', () => {
  it('gives the time of day in UTC to the second', () => {
    expect(utcClock('2026-12-22T11:40:08Z')).toBe('11:40:08 UTC');
    expect(utcClock('2026-12-22T13:40:08+02:00')).toBe('11:40:08 UTC');
  });
});

describe('count', () => {
  it('agrees in French: 0 and 1 singular', () => {
    expect(count(0, 'alerte', 'alertes')).toBe('0 alerte');
    expect(count(1, 'alerte affichée', 'alertes affichées')).toBe('1 alerte affichée');
    expect(count(3, 'alerte', 'alertes')).toBe('3 alertes');
  });
});

describe('detector in the export and the filter', () => {
  const base = { alert_id: 'a1', camera_id: 'syp-n-mobo-c', status: 'PENDING_CONFIRMATION', t_first_detection: '2017-07-08T20:43:43Z', confidence: 0.99 };
  const ref = { ...base, models: { M3: 'baseline-resnet34-onnx@0.1' } };
  const m3 = { ...base, alert_id: 'a2', models: { M3: 'm3-lstm-transformer-t5-onnx@0.1' } };

  it('exports the reference model under its own name', () => {
    const csv = alertsToCsv([ref, m3]);
    expect(csv).toContain('Référence ResNet-34 (1 image)=baseline-resnet34-onnx@0.1');
    expect(csv).toContain('M3 temporel=m3-lstm-transformer-t5-onnx@0.1');
    expect(csv).not.toContain('M3=baseline');
  });

  it('finds each alert by the name of its detector', () => {
    expect(filterAlerts([ref, m3], { query: 'référence' }).map((a) => a.alert_id)).toEqual(['a1']);
    expect(filterAlerts([ref, m3], { query: 'M3' }).map((a) => a.alert_id)).toEqual(['a2']);
  });
});
