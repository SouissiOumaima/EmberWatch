// Short names for the on-screen caption of a demo scenario, e.g.
// « Whittier 2017 (détection) / Alisal 2021 (prévision) ».

// WildfireSpreadTS fires whose name is known. fire_25639187 is the Alisal Fire: member 3 matched
// it to the CAL FIRE incident (started 2021-10-11, https://www.fire.ca.gov/incidents/2021/10/11/alisal-fire/).
export const FORECAST_FIRE_NAMES = { fire_25639187: 'Alisal' };

// FIgLib sequence id « 20170708_Whittier_syp-n-mobo-c » -> « Whittier 2017 »; generic names
// (« FIRE ») give the date instead: « feu du 18/07/2018 ».
export function detectionLabel(sequenceId) {
  const match = /^(\d{4})(\d{2})(\d{2})[_-]([^_]+?)[_-]/.exec(sequenceId ?? '');
  if (!match) return null;
  const [, year, month, day, rawName] = match;
  const name = rawName.replace(/[-_]?fire$/i, '').replace(/([a-z])([A-Z])/g, '$1 $2');
  if (!name || /^fire$/i.test(rawName)) return `feu du ${day}/${month}/${year}`;
  return `${name} ${year}`;
}

export function forecastLabel(forecast) {
  if (!forecast) return null;
  const year = String(forecast.issued_for ?? '').slice(0, 4);
  const name = FORECAST_FIRE_NAMES[forecast.fire_event_id];
  return name ? `${name} ${year}`.trim() : forecast.fire_event_id;
}

// I6 `calibrated`: whether the probabilities were calibrated (member 3's export); unknown if absent.
export function calibrationLabel(forecast) {
  if (forecast?.calibrated === true) return 'probabilités calibrées';
  if (forecast?.calibrated === false) return 'probabilités non calibrées';
  return null;
}

const unique = (values) => [...new Set(values.filter(Boolean))];

// Caption of the map when a forecast layer is shown next to detections; null otherwise.
export function scenarioCaption(alerts = [], forecasts = []) {
  const detections = unique(alerts.map((a) => detectionLabel(a.sequence_id)));
  const predictions = unique(forecasts.map(forecastLabel));
  if (!predictions.length) return null;
  const parts = [];
  if (detections.length) parts.push(`${detections.join(', ')} (détection)`);
  parts.push(`${predictions.join(', ')} (prévision)`);
  return parts.join(' / ');
}
