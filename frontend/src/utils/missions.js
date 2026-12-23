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

// Alert of a mission as the control room can show it. Missions are kept in the accounts
// database, alerts only in the memory of the API by default: after a restart a mission can
// point to an alert this server no longer has, and its link would lead nowhere.
export function missionAlert(mission, alertsById, loading) {
  const alert = alertsById[mission.alert_id];
  if (alert) return { title: `Caméra ${alert.camera_id}`, link: `/plateforme/alertes/${mission.alert_id}`, note: null };
  return {
    title: `Alerte ${mission.alert_id.slice(0, 8)}`,
    link: null,
    note: loading
      ? null
      : "Alerte absente de ce serveur : les alertes sont gardées en mémoire et perdues au redémarrage de l'API.",
  };
}
