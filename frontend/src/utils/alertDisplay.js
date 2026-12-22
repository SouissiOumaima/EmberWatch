// Display helpers for the Alert record (contracts/alert.schema.json).

// evidence_frames are plain strings in the contract (file names or URLs). A frame is shown as
// an image when it is already a URL, or when a base URL is configured; otherwise only its name.
export function evidenceSrc(frame, baseUrl = '') {
  if (/^(https?:|data:|blob:|\/)/i.test(frame)) return frame;
  if (!baseUrl) return null;
  return `${baseUrl.replace(/\/+$/, '')}/${frame.split('/').map(encodeURIComponent).join('/')}`;
}

export const LOCATION_METHODS = {
  DEM_RAY: 'Rayon de visée sur le relief (MNT)',
  TRIANGULATION: 'Triangulation (plusieurs caméras)',
  CAMERA_POSITION:
    'Position de la caméra seulement (± 10 km par défaut, plus si le cap est incertain) : visée non croisée avec le relief, par exemple caméra non calibrée',
};

export function formatDistance(meters) {
  if (meters == null || Number.isNaN(meters)) return 'inconnue';
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(meters < 10000 ? 1 : 0).replace('.', ',')} km`;
}

// Latitude, longitude in decimal degrees: one format on every page (a decimal comma would
// clash with the comma between the two numbers).
export function formatLatLon(lat, lon, digits = 4) {
  return `${lat.toFixed(digits)}, ${lon.toFixed(digits)}`;
}

// Short description of where the fire is and how precise that is.
export function describeLocation(location) {
  if (!location) {
    return { text: 'Pas encore localisée', uncertainty: null, coarse: true };
  }
  const { lat, lon, uncertainty_m: uncertainty, method } = location;
  return {
    text: formatLatLon(lat, lon),
    uncertainty: `± ${formatDistance(uncertainty)}`,
    method: LOCATION_METHODS[method] ?? method,
    // the camera-position stub is not a fire position: say so instead of pointing at it
    coarse: method === 'CAMERA_POSITION' || uncertainty >= 5000,
  };
}

// Which detector produced the alert, from its `models` field (contract). The worker of member 1
// always fills the key M3, even without the M3 head: only its value tells. baseline-…@… is the
// single-frame reference ResNet-34 with the calibrated alert rule (the demo setting of the M3
// model card); any other value is the temporal M3 head. The demo replay of member 2 fills M2.
export const REFERENCE_LABEL = 'Référence ResNet-34 (1 image)';
export const isReferenceModel = (version) => typeof version === 'string' && version.startsWith('baseline-');

export function detectorOf(models) {
  const m = models ?? {};
  if (isReferenceModel(m.M3)) {
    return {
      short: REFERENCE_LABEL,
      label: `${REFERENCE_LABEL}, worker du membre 1 avec la règle d’alerte calibrée`,
      version: m.M3,
    };
  }
  if (m.M3) return { short: 'M3 temporel', label: 'M3 temporel, worker du membre 1', version: m.M3 };
  if (m.M2) return { short: 'M2 · YOLO', label: 'YOLO + SAHI image par image, règle 2 sur 5 (M2, membre 2)', version: m.M2 };
  return { short: 'non indiqué', label: 'Détecteur non indiqué par l’alerte', version: null };
}

// The `models` field as text, with the key M3 named after its value: the worker writes the
// reference model under that key too, and the screen must not call it M3.
export function modelsText(models, { pair = ' : ', sep = ' · ' } = {}) {
  return Object.entries(models ?? {})
    .map(([k, v]) => `${k === 'M3' ? (isReferenceModel(v) ? REFERENCE_LABEL : 'M3 temporel') : k}${pair}${v}`)
    .join(sep);
}
