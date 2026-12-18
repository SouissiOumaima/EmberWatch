// Visual of the sign-in screens: hills of pine and cork oak of the north-west, a tower camera
// whose beam sweeps slowly, a thin smoke column behind a ridge. SVG only; still frame when the
// system asks for reduced motion.
import { useReducedMotion } from 'framer-motion';

const PINES = [
  [30, 300, 1], [62, 292, 1.2], [96, 304, 0.9], [140, 286, 1.3], [182, 298, 1], [226, 290, 1.15],
  [300, 306, 0.9], [338, 296, 1.2], [380, 302, 1], [424, 288, 1.3], [470, 300, 1], [512, 292, 1.2],
  [556, 302, 0.95], [590, 296, 1.1],
];
const FRONT = [
  [12, 360, 1.5], [70, 352, 1.8], [130, 366, 1.4], [420, 356, 1.7], [486, 364, 1.5], [548, 350, 1.9],
];
const SMOKE = [366, 236];

function Pine({ x, y, s, className }) {
  const h = 34 * s;
  const w = 11 * s;
  return (
    <path
      className={className}
      d={`M${x} ${y - h} L${x - w * 0.55} ${y - h * 0.55} H${x - w * 0.3} L${x - w} ${y} H${x + w} L${
        x + w * 0.3
      } ${y - h * 0.55} H${x + w * 0.55} Z`}
    />
  );
}

export default function ForestScene() {
  const still = useReducedMotion();
  return (
    <svg viewBox="0 0 600 420" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <defs>
        <linearGradient id="fs-beam" x1="0" x2="1">
          <stop offset="0" stopColor="#ffe9c7" stopOpacity="0.35" />
          <stop offset="1" stopColor="#ffe9c7" stopOpacity="0" />
        </linearGradient>
        <filter id="fs-blur" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="7" />
        </filter>
      </defs>

      {/* smoke behind the far ridge */}
      <g filter="url(#fs-blur)">
        {[0, 1, 2, 3, 4, 5].map((i) =>
          still ? (
            <circle key={i} cx={SMOKE[0] + i * 6} cy={SMOKE[1] - i * 26} r={10 + i * 6} fill="#cfd6d1" opacity={0.4 - i * 0.07} />
          ) : (
            <circle key={i} cx={SMOKE[0]} cy={SMOKE[1]} r="8" fill="#cfd6d1" opacity="0">
              <animate attributeName="cy" values={`${SMOKE[1]};${SMOKE[1] - 120}`} dur="6s" begin={`${i}s`} repeatCount="indefinite" />
              <animate attributeName="cx" values={`${SMOKE[0]};${SMOKE[0] + 8};${SMOKE[0] + 30}`} dur="6s" begin={`${i}s`} repeatCount="indefinite" />
              <animate attributeName="r" values="6;34" dur="6s" begin={`${i}s`} repeatCount="indefinite" />
              <animate attributeName="opacity" values="0;0.45;0" keyTimes="0;0.2;1" dur="6s" begin={`${i}s`} repeatCount="indefinite" />
            </circle>
          ),
        )}
      </g>

      <path d="M0 250 Q90 200 190 236 T390 226 T600 214 V420 H0Z" fill="#2c6146" opacity="0.55" />
      <path d="M0 290 Q120 244 250 276 T600 262 V420 H0Z" fill="#1f4d36" />
      {PINES.map(([x, y, s]) => (
        <Pine key={`${x}-${y}`} x={x} y={y} s={s} className="fs-pine" />
      ))}

      {/* tower camera with a slow sweeping beam */}
      <g transform="translate(250 262)">
        <g transform={`rotate(${still ? -14 : -40})`}>
          {!still && (
            <animateTransform
              attributeName="transform"
              type="rotate"
              values="-40;-6;-40"
              dur="9s"
              repeatCount="indefinite"
              calcMode="spline"
              keySplines="0.45 0 0.55 1;0.45 0 0.55 1"
            />
          )}
          <path d="M0 0 L190 -34 A193 193 0 0 1 190 34 Z" fill="url(#fs-beam)" />
        </g>
        <path d="M-8 40 L0 2 L8 40 M-5 26 H5 M-6 26 L3 12" stroke="#0e2318" strokeWidth="2" fill="none" />
        <rect x="-6" y="-7" width="12" height="9" rx="2" fill="#0e2318" />
        <circle cx="0" cy="-2.5" r="2" fill="#e70013" />
      </g>

      <path d="M0 340 Q140 300 300 330 T600 320 V420 H0Z" fill="#163b29" />
      {FRONT.map(([x, y, s]) => (
        <Pine key={`${x}-${y}`} x={x} y={y} s={s} className="fs-pine-front" />
      ))}
      <path d="M0 384 Q160 360 320 380 T600 372 V420 H0Z" fill="#0f2c1e" />
    </svg>
  );
}
