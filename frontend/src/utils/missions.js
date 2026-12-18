// Field missions: labels, the order of the statuses and the links given to the field team.
export const MISSION_STEPS = [
  { status: 'created', label: 'Mission créée', short: 'Créée' },
  { status: 'en_route', label: 'Équipe en route', short: 'En route' },
  { status: 'on_site', label: 'Équipe sur place', short: 'Sur place' },
  { status: 'contained', label: 'Feu maîtrisé', short: 'Maîtrisé' },
];

export function missionLabel(status) {
  return MISSION_STEPS.find((s) => s.status === status)?.label ?? status;
}

// Index of the status in the sequence (-1 if unknown): a step can only move forward.
export function missionStep(status) {
  return MISSION_STEPS.findIndex((s) => s.status === status);
}

export function canMoveTo(current, next) {
  return missionStep(next) > missionStep(current);
}

// Google Maps itinerary to a point, from where the phone is.
export function itineraryUrl(lat, lon) {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat.toFixed(6)},${lon.toFixed(6)}`;
}

// A link opened on « localhost » cannot work on a phone: the platform must be reached by the
// address of the computer on the network (see docs/demo.md).
export function isLocalOrigin(origin) {
  return /^https?:\/\/(localhost|127\.|\[::1\])/.test(origin);
}

// Date of the original camera image, from the FIgLib frame name « <epoch>_<offset>.jpg ».
export function imageDateFromFrame(path) {
  const match = /(?:^|\/)(\d{9,11})_[+-]\d+\.jpe?g$/i.exec(path ?? '');
  return match ? new Date(Number(match[1]) * 1000) : null;
}
