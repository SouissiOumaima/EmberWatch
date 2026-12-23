// Reference latency of the platform, measured once and shown on the home page and the health page.
// Source: data/interim/frame_detection/latency_e2e_trials_2026-12-18.json (3 trials, 9 alerts):
// first paint of the alert card in the browser − end of processing of the frame that fires the
// alert (demo_replay.py), same machine clock.
export const LATENCY_REFERENCE = {
  minMs: 99,
  maxMs: 305,
  alerts: 9,
  trials: 3,
  date: '18/12',
  limitMs: 10000,
};

export function latencyRangeText(ref = LATENCY_REFERENCE) {
  return `${ref.minMs} à ${ref.maxMs} ms`;
}

export function latencySourceText(ref = LATENCY_REFERENCE) {
  return (
    `Démo du ${ref.date}, ${ref.alerts} alertes sur ${ref.trials} essais : de ${latencyRangeText(ref)} ` +
    `entre l'image traitée et l'alerte à l'écran, la 1re alerte d'un essai est la plus lente ` +
    `(exigence : ${ref.limitMs / 1000} s).`
  );
}
