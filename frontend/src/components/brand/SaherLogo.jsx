// Logo of Saher (« celui qui veille ») : a stylised eye in Tunisian red, whose pupil is a white
// disc with the red crescent and star, and a small fir tree under it. Readable at 32 px.
const STAR = (() => {
  const points = [];
  for (let i = 0; i < 10; i += 1) {
    const r = i % 2 === 0 ? 3.1 : 1.25;
    const a = ((180 + i * 36) * Math.PI) / 180;
    points.push(`${(35.2 + r * Math.cos(a)).toFixed(2)},${(28 + r * Math.sin(a)).toFixed(2)}`);
  }
  return points.join(' ');
})();

export function SaherMark({ size = 32, className, title }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      className={className}
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : 'true'}
    >
      {title && <title>{title}</title>}
      <path d="M3 28 C15 9.5 49 9.5 61 28 C49 46.5 15 46.5 3 28 Z" fill="var(--logo-red, #c40012)" />
      <circle cx="32" cy="28" r="11.5" fill="#fff" />
      <circle cx="30.4" cy="28" r="8.4" fill="var(--logo-red, #c40012)" />
      <circle cx="32.6" cy="28" r="6.7" fill="#fff" />
      <polygon points={STAR} fill="var(--logo-red, #c40012)" />
      <path d="M32 44 L26.5 51.5 H29.2 L24.5 58.5 H39.5 L34.8 51.5 H37.5 Z" fill="var(--logo-green, #1f5f3f)" />
      <rect x="30.6" y="58.2" width="2.8" height="4" rx="0.6" fill="var(--logo-green, #1f5f3f)" />
    </svg>
  );
}

export default function SaherLogo({ size = 32, withName = true, className = 'brand-logo' }) {
  return (
    <span className={className}>
      <SaherMark size={size} />
      {withName && <span className="brand-name">Saher</span>}
    </span>
  );
}
