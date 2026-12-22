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
  CAMERA_POSITION: 'Position de la caméra seulement (direction non résolue)',
};

export function formatDistance(meters) {
  if (meters == null || Number.isNaN(meters)) return 'inconnue';
  if (meters < 1000) return `${Math.round(meters)} m`;
  return `${(meters / 1000).toFixed(meters < 10000 ? 1 : 0).replace('.', ',')} km`;
}

// Short description of where the fire is and how precise that is.
export function describeLocation(location) {
  if (!location) {
    return { text: 'Pas encore localisée', uncertainty: null, coarse: true };
  }
  const { lat, lon, uncertainty_m: uncertainty, method } = location;
  return {
    text: `${lat.toFixed(4)}, ${lon.toFixed(4)}`,
    uncertainty: `± ${formatDistance(uncertainty)}`,
    method: LOCATION_METHODS[method] ?? method,
    // the camera-position stub is not a fire position: say so instead of pointing at it
    coarse: method === 'CAMERA_POSITION' || uncertainty >= 5000,
  };
}
