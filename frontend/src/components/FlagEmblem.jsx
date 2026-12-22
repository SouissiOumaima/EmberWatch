// Discreet nod to the Tunisian flag: the crescent and star on a red disc, drawn simply.
function starPoints(cx, cy, outer, inner, rotation) {
  const points = [];
  for (let i = 0; i < 10; i += 1) {
    const radius = i % 2 === 0 ? outer : inner;
    const angle = ((rotation + i * 36) * Math.PI) / 180;
    points.push(`${(cx + radius * Math.cos(angle)).toFixed(2)},${(cy + radius * Math.sin(angle)).toFixed(2)}`);
  }
  return points.join(' ');
}

const STAR = starPoints(13.9, 12, 2.5, 1, 180);

export default function FlagEmblem({ size = 18, className }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="12" fill="var(--flag)" />
      <circle cx="12" cy="12" r="7" fill="#fff" />
      <circle cx="11.2" cy="12" r="5.3" fill="var(--flag)" />
      <circle cx="12.6" cy="12" r="4.3" fill="#fff" />
      <polygon points={STAR} fill="var(--flag)" />
    </svg>
  );
}
