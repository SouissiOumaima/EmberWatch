// Degraded cameras reported by the replay worker (status file of `--status-file`, PR #38),
// as served by GET /health/system. Reasons come from emberwatch.temporal_detection.frame_checks.
export const WORKER_REASONS = {
  missing: 'image absente ou illisible',
  invalid: "taille d'image inattendue",
  dark: 'image trop sombre (nuit) : détection suspendue',
  flat: 'image uniforme (brouillard, capteur vide) : détection suspendue',
  gap: 'trou dans les images : historique remis à zéro',
  moved: 'vue de la caméra déplacée : historique remis à zéro, cap à vérifier',
  late: 'worker en retard : image ancienne sautée',
};

export function reasonText(camera) {
  return WORKER_REASONS[camera.reason] || camera.message || camera.reason || 'motif inconnu';
}

// One line describing the state of the status file, never a made-up value.
export function workerStatusSummary(status) {
  if (!status || !status.configured) {
    return 'Fichier d’état du worker non configuré (variable WORKER_STATUS_FILE du serveur, écrit par l’option --status-file du worker).';
  }
  if (!status.present) return `Fichier d’état absent : ${status.file}. Le worker ne l’a pas encore écrit.`;
  if (status.error) return `Fichier d’état illisible (${status.error}) : ${status.file}.`;
  if (!status.cameras.length) return 'Aucune caméra en mode dégradé.';
  const n = status.cameras.length;
  return `${n} caméra${n > 1 ? 's' : ''} en mode dégradé.`;
}
