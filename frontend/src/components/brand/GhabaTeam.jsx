// Logo of the team « Ghaba Team » (ghaba : la forêt) : a forest-green disc, three fir trees for
// Hadil, Oumaima and Wiem, and a red star above them.
function Fir({ x, base, height, width }) {
  return (
    <path
      d={`M${x} ${base - height} L${x - width * 0.6} ${base - height * 0.45} H${x - width * 0.3} L${x - width} ${base} H${x + width} L${x + width * 0.3} ${base - height * 0.45} H${x + width * 0.6} Z`}
      fill="#e8f2ec"
    />
  );
}

function star(cx, cy, outer, inner) {
  const pts = [];
  for (let i = 0; i < 10; i += 1) {
    const r = i % 2 === 0 ? outer : inner;
    const a = ((-90 + i * 36) * Math.PI) / 180;
    pts.push(`${(cx + r * Math.cos(a)).toFixed(2)},${(cy + r * Math.sin(a)).toFixed(2)}`);
  }
  return pts.join(' ');
}

export default function GhabaTeam({ size = 48, title = 'Logo de Ghaba Team' }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={title}>
      <circle cx="32" cy="32" r="31" fill="#1f5f3f" />
      <circle cx="32" cy="32" r="31" fill="none" stroke="#174a31" strokeWidth="2" />
      <polygon points={star(32, 15, 5.2, 2.1)} fill="#e70013" />
      <Fir x={19} base={50} height={20} width={8} />
      <Fir x={45} base={50} height={20} width={8} />
      <Fir x={32} base={52} height={27} width={10} />
      <rect x="15" y="50" width="34" height="2.4" rx="1.2" fill="#e8f2ec" opacity="0.7" />
    </svg>
  );
}
