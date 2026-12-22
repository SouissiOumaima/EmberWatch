// Animated hero of the home page, in SVG only (no video): the outline of Tunisia draws itself,
// the view closes in on the north-west forests, a thin column of smoke rises, a tower camera
// turns towards it with its field of view, a detection box and an « Alerte » badge appear.
// The intro uses framer-motion; the soft loop uses SVG animations. With reduced motion the
// final frame is shown still.
import { motion, useReducedMotion } from 'framer-motion';
import { SIMULATED_CAMERAS_BADGE } from '../utils/simulation.js';
import {
  NORTHWEST_FOREST_PATH,
  TUNISIA_PATHS,
  TUNISIA_PLACES,
} from './tunisiaShape.js';

const FULL_VIEW = '-224 0 750 600';
const ZOOM_VIEW = '54 18 150 120';
const SMOKE = [100.5, 79.5];
const TOWER = [150, 97];
const AIM = (Math.atan2(SMOKE[1] - TOWER[1], SMOKE[0] - TOWER[0]) * 180) / Math.PI;
const REST = -40; // camera looking north-east before it finds the smoke
const LOOP_START = 4.8; // seconds
const LOOP = 8; // seconds per cycle

// Field of view: a wedge along +x from the apex, rotated afterwards.
const CONE = 'M0 0 L60 -13 A61.4 61.4 0 0 1 60 13 Z';
const GRATICULE_X = [54.3, 116.6, 178.9];
const GRATICULE_Y = [65.1, 140.3];
const LABELS = {
  Tabarka: [-3, -3.5, 'end'],
  'Aïn Draham': [-3, 2, 'end'],
  Jendouba: [0, 6.5, 'middle'],
  Béja: [0, -3.5, 'middle'],
  Bizerte: [3, -2.5, 'start'],
  Tunis: [-3, 5.5, 'end'],
};

const loop = (rest) => ({
  begin: `${LOOP_START}s`,
  dur: `${LOOP}s`,
  repeatCount: 'indefinite',
  ...rest,
});

export default function HeroScene() {
  const still = useReducedMotion();
  const coneTransform = `translate(${TOWER[0]} ${TOWER[1]})`;

  return (
    <figure className="hero-figure">
      <div className="hero-scene">
      <span className="hero-sim-badge">{SIMULATED_CAMERAS_BADGE}</span>
      <motion.svg
        viewBox={still ? ZOOM_VIEW : FULL_VIEW}
        initial={still ? false : { viewBox: FULL_VIEW }}
        animate={{ viewBox: ZOOM_VIEW }}
        transition={{ delay: 2.3, duration: 1.6, ease: [0.65, 0, 0.35, 1] }}
        role="img"
        aria-labelledby="hero-scene-title"
        preserveAspectRatio="xMidYMid meet"
      >
        <title id="hero-scene-title">
          Illustration : la carte de la Tunisie se dessine, les forêts du nord-ouest (Jendouba,
          Béja, Bizerte, Aïn Draham) apparaissent en vert, une colonne de fumée monte, une
          caméra de tour simulée la repère et une alerte s'affiche. Aucune caméra n'est installée
          en Tunisie : les résultats viennent des caméras FIgLib de Californie.
        </title>
        <defs>
          <radialGradient id="hs-cone" cx="0" cy="0.5" r="1">
            <stop offset="0" stopColor="var(--flag)" stopOpacity="0.42" />
            <stop offset="1" stopColor="var(--flag)" stopOpacity="0.02" />
          </radialGradient>
          <filter id="hs-blur" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="1.4" />
          </filter>
          <filter id="hs-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="2.5" />
          </filter>
          <pattern id="hs-trees" width="7" height="6" patternUnits="userSpaceOnUse">
            <path d="M1.8 0.5 L0.8 2.7 H2.8Z M5.3 3.4 L4.3 5.6 H6.3Z" className="hs-tree" />
          </pattern>
          <clipPath id="hs-land">
            {TUNISIA_PATHS.map((d) => (
              <path key={d.slice(0, 24)} d={d} />
            ))}
          </clipPath>
        </defs>

        <g className="hs-graticule">
          {GRATICULE_X.map((x) => (
            <line key={x} x1={x} x2={x} y1="-50" y2="650" />
          ))}
          {GRATICULE_Y.map((y) => (
            <line key={y} x1="-250" x2="560" y1={y} y2={y} />
          ))}
        </g>

        {/* the country: fill fades in once the outline is drawn */}
        <motion.g
          initial={still ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 1.7, duration: 0.9 }}
        >
          {TUNISIA_PATHS.map((d) => (
            <path key={d.slice(0, 24)} d={d} className="hs-land" />
          ))}
        </motion.g>
        {TUNISIA_PATHS.map((d, i) => (
          <motion.path
            key={`o-${d.slice(0, 24)}`}
            d={d}
            className="hs-outline"
            vectorEffect="non-scaling-stroke"
            initial={still ? false : { pathLength: 0, opacity: 0 }}
            animate={{ pathLength: 1, opacity: 1 }}
            transition={{
              pathLength: { delay: 0.2 + i * 0.25, duration: i === 0 ? 2 : 0.5, ease: 'easeInOut' },
              opacity: { delay: 0.2 + i * 0.25, duration: 0.2 },
            }}
          />
        ))}

        {/* forests of the north-west, kept inside the coastline */}
        <motion.g
          clipPath="url(#hs-land)"
          initial={still ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 3.4, duration: 1.1 }}
        >
          <path d={NORTHWEST_FOREST_PATH} className="hs-forest" />
          <path d={NORTHWEST_FOREST_PATH} fill="url(#hs-trees)" />
        </motion.g>

        <motion.g
          initial={still ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 3.7, duration: 0.8 }}
        >
          <text className="hs-sea" x="150" y="28">
            Mer Méditerranée
          </text>
          {Object.entries(TUNISIA_PLACES).map(([name, [x, y]]) => {
            const [dx, dy, anchor] = LABELS[name];
            return (
              <g key={name}>
                <circle cx={x} cy={y} r="0.9" className="hs-town" />
                <text x={x + dx} y={y + dy} textAnchor={anchor} className="hs-label">
                  {name}
                </text>
              </g>
            );
          })}
        </motion.g>

        {/* smoke column: three soft puffs that rise and widen, then fade */}
        <motion.g
          initial={still ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: LOOP_START - 0.4, duration: 0.8 }}
          filter="url(#hs-blur)"
        >
          {[0, 1, 2, 3].map((i) =>
            still ? (
              <circle
                key={i}
                cx={SMOKE[0] + i * 1.2}
                cy={SMOKE[1] - 4 - i * 7}
                r={2.2 + i * 1.6}
                className="hs-smoke"
                opacity={0.55 - i * 0.12}
              />
            ) : (
              <circle key={i} cx={SMOKE[0]} cy={SMOKE[1]} r="2" className="hs-smoke" opacity="0">
                <animate
                  attributeName="cy"
                  values={`${SMOKE[1]};${SMOKE[1] - 28}`}
                  dur="3.6s"
                  begin={`${i * 0.9}s`}
                  repeatCount="indefinite"
                />
                <animate
                  attributeName="cx"
                  values={`${SMOKE[0]};${SMOKE[0] + 1.5};${SMOKE[0] + 5}`}
                  dur="3.6s"
                  begin={`${i * 0.9}s`}
                  repeatCount="indefinite"
                />
                <animate
                  attributeName="r"
                  values="1.8;8"
                  dur="3.6s"
                  begin={`${i * 0.9}s`}
                  repeatCount="indefinite"
                />
                <animate
                  attributeName="opacity"
                  values="0;0.75;0"
                  keyTimes="0;0.2;1"
                  dur="3.6s"
                  begin={`${i * 0.9}s`}
                  repeatCount="indefinite"
                />
              </circle>
            ),
          )}
          <circle cx={SMOKE[0]} cy={SMOKE[1] + 0.4} r="1.1" className="hs-ember" />
        </motion.g>

        {/* tower camera and its field of view */}
        <motion.g
          initial={still ? false : { opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: LOOP_START - 0.6, duration: 0.7 }}
        >
          <g transform={coneTransform}>
            <g transform={`rotate(${still ? AIM : REST})`}>
              {!still && (
                <animateTransform
                  attributeName="transform"
                  type="rotate"
                  values={`${REST};${REST};${AIM};${AIM};${REST}`}
                  keyTimes="0;0.1;0.32;0.88;1"
                  calcMode="spline"
                  keySplines="0 0 1 1;0.6 0 0.3 1;0 0 1 1;0.6 0 0.3 1"
                  {...loop({})}
                />
              )}
              <path d={CONE} fill="url(#hs-cone)" className="hs-cone" />
            </g>
          </g>
          <g className="hs-tower">
            <path
              d={`M${TOWER[0] - 3.2} ${TOWER[1] + 10} L${TOWER[0]} ${TOWER[1] + 1} L${
                TOWER[0] + 3.2
              } ${TOWER[1] + 10} M${TOWER[0] - 2.1} ${TOWER[1] + 6.8} H${TOWER[0] + 2.1} M${
                TOWER[0] - 2.2
              } ${TOWER[1] + 6.8} L${TOWER[0] + 1.2} ${TOWER[1] + 3.6}`}
            />
            <rect x={TOWER[0] - 2} y={TOWER[1] - 1.6} width="4" height="2.8" rx="0.6" />
            <circle cx={TOWER[0]} cy={TOWER[1] - 0.2} r="0.8" className="hs-lens" />
          </g>
        </motion.g>

        {/* detection box, pulse and « Alerte » badge, once the camera faces the smoke */}
        <g opacity={still ? 1 : 0}>
          {!still && (
            <animate
              attributeName="opacity"
              values="0;0;1;1;0;0"
              keyTimes="0;0.34;0.38;0.84;0.9;1"
              {...loop({})}
            />
          )}
          <rect
            x={SMOKE[0] - 5}
            y={SMOKE[1] - 25}
            width="13"
            height="27"
            rx="1"
            className="hs-box"
            vectorEffect="non-scaling-stroke"
          />
          <circle cx={SMOKE[0]} cy={SMOKE[1]} r="3" className="hs-pulse" filter="url(#hs-glow)">
            {!still && (
              <>
                <animate attributeName="r" values="2;12" dur="1.6s" repeatCount="indefinite" />
                <animate attributeName="opacity" values="0.7;0" dur="1.6s" repeatCount="indefinite" />
              </>
            )}
          </circle>
          <g transform={`translate(${SMOKE[0] + 9} ${SMOKE[1] - 30})`}>
            <rect width="25" height="8.4" rx="4.2" className="hs-badge" />
            <circle cx="4.4" cy="4.2" r="1.3" fill="#fff">
              {!still && (
                <animate attributeName="opacity" values="1;0.3;1" dur="1.2s" repeatCount="indefinite" />
              )}
            </circle>
            <text x="7.4" y="5.9" className="hs-badge-text">
              Alerte
            </text>
          </g>
        </g>
      </motion.svg>
      </div>
      <ul className="hero-legend" aria-label="Légende de l'illustration">
        <li>
          <span className="legend-dot forest" aria-hidden="true" /> Forêts du nord-ouest
        </li>
        <li>
          <span className="legend-dot cone" aria-hidden="true" /> Champ de vision d'une caméra
          simulée
        </li>
        <li>
          <span className="legend-dot alert" aria-hidden="true" /> Fumée détectée
        </li>
      </ul>
    </figure>
  );
}
