// Threshold lab: only the thresholds that were evaluated, never an interpolated value.

// Index of the evaluated threshold closest to `value` (ties: the lower threshold).
export function nearestIndex(points, value) {
  let best = 0;
  points.forEach((p, i) => {
    if (Math.abs(p.threshold - value) < Math.abs(points[best].threshold - value)) best = i;
  });
  return best;
}

// Linear scale [d0, d1] -> [r0, r1].
export function scale([d0, d1], [r0, r1]) {
  const k = d1 === d0 ? 0 : (r1 - r0) / (d1 - d0);
  return (v) => r0 + (v - d0) * k;
}

// Round axis ticks: 0, 10, 20… for a maximum of 35.
export function niceTicks(max, count = 4) {
  if (!(max > 0)) return [0, 1];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const ticks = [];
  for (let v = 0; v <= max + step * 0.999; v += step) ticks.push(Number(v.toFixed(10)));
  return ticks;
}

export const decimalFr = (v, digits = 2) =>
  v == null ? '—' : v.toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
