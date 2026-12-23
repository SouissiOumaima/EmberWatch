// Colour bins for next-day fire probability, shared by the map layer and its legend.
export const PROBABILITY_BINS = [
  { min: 0.05, color: '#fee08b' },
  { min: 0.2, color: '#fdae61' },
  { min: 0.4, color: '#f46d43' },
  { min: 0.6, color: '#d73027' },
  { min: 0.8, color: '#a50026' },
];

export const MIN_DISPLAYED_PROBABILITY = PROBABILITY_BINS[0].min;

export function probabilityColor(p) {
  let color = null;
  for (const bin of PROBABILITY_BINS) {
    if (p >= bin.min) {
      color = bin.color;
    }
  }
  return color;
}
