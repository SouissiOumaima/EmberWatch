import { describe, expect, it } from 'vitest';
import { calibrationLabel, detectionLabel, forecastLabel, scenarioCaption } from './scenario.js';
import { isFigLibFrame } from './credits.js';

describe('scenario caption', () => {
  it('names FIgLib detections by fire and year', () => {
    expect(detectionLabel('20170708_Whittier_syp-n-mobo-c')).toBe('Whittier 2017');
    expect(detectionLabel('20200614_DrumCanyon_syp-w-mobo-c')).toBe('Drum Canyon 2020');
    expect(detectionLabel('20261015_HendersonFire_buff-s-mobo-c')).toBe('Henderson 2026');
    expect(detectionLabel('20180718_FIRE_syp-w-mobo-c')).toBe('feu du 18/07/2018');
    expect(detectionLabel('20210810-Lyonsfire-housefire-lp-n-mobo-c')).toBe('Lyons 2021');
    expect(detectionLabel(null)).toBeNull();
  });

  it('names the Alisal forecast and keeps unknown ids', () => {
    expect(forecastLabel({ fire_event_id: 'fire_25639187', issued_for: '2021-10-13' })).toBe('Alisal 2021');
    expect(forecastLabel({ fire_event_id: 'evt-0457', issued_for: '2024-07-19' })).toBe('evt-0457');
  });

  it('builds the demo caption, only when a forecast is shown', () => {
    const alerts = [{ sequence_id: '20170708_Whittier_syp-n-mobo-c' }, { sequence_id: '20170708_Whittier_syp-n-mobo-c' }];
    const forecasts = [{ fire_event_id: 'fire_25639187', issued_for: '2021-10-13' }];
    expect(scenarioCaption(alerts, forecasts)).toBe('Whittier 2017 (détection) / Alisal 2021 (prévision)');
    expect(scenarioCaption([], forecasts)).toBe('Alisal 2021 (prévision)');
    expect(scenarioCaption(alerts, [])).toBeNull();
  });
});

describe('FIgLib frames', () => {
  it('recognises FIgLib frame names only', () => {
    expect(isFigLibFrame('20170708_Whittier_syp-n-mobo-c/1499546503_+00240.jpg')).toBe(true);
    expect(isFigLibFrame('seq/1531940629_-00060.jpg')).toBe(true);
    expect(isFigLibFrame('t0.jpg')).toBe(false);
    expect(isFigLibFrame('t-3min.jpg')).toBe(false);
    expect(isFigLibFrame(undefined)).toBe(false);
  });
});

describe('forecast calibration', () => {
  it('says whether the I6 probabilities are calibrated', () => {
    expect(calibrationLabel({ calibrated: true })).toBe('probabilités calibrées');
    expect(calibrationLabel({ calibrated: false })).toBe('probabilités non calibrées');
    expect(calibrationLabel({})).toBeNull();
  });
});
