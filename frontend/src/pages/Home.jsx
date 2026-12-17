import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BellRing,
  Cctv,
  Filter,
  Flame,
  MapPin,
  Moon,
  ScanSearch,
  Sun,
} from 'lucide-react';
import { usePrefs } from '../state/session.jsx';

// Every figure below comes from a file of the repository (source in `source`).
const KEY_FIGURES = [
  {
    value: '0,837',
    label: 'mAP@0,5 du détecteur de fumée',
    source: 'Test D-Fire, 4 306 images (fiche du modèle M2)',
  },
  {
    value: '−72 %',
    label: 'de fausses alarmes grâce à la persistance « 2 sur 5 »',
    source: 'FIgLib test, 85,5 → 23,9 par caméra-jour',
  },
  {
    value: '60 ms',
    label: "au plus entre l'image traitée et l'alerte à l'écran",
    source: 'Démo, 3 alertes mesurées dans le navigateur (exigence : 10 s)',
  },
  {
    value: '123',
    label: 'caméras de tour décrites (position, cap, champ de vision)',
    source: 'Réseau HPWREN, fichier des caméras I5',
  },
];

const STEPS = [
  { icon: Cctv, title: 'Caméra de tour', text: 'Une image par minute, jour et nuit, depuis un point haut.' },
  { icon: ScanSearch, title: "L'IA détecte la fumée", text: 'YOLO découpe l’image en tuiles pour voir les fumées lointaines.' },
  { icon: Filter, title: 'Fausses alarmes filtrées', text: 'La fumée doit persister ; nuages, brume et reflets sont écartés.' },
  { icon: MapPin, title: 'Localisation', text: 'Le cap de la caméra et le relief donnent une position et son incertitude.' },
  { icon: BellRing, title: "Alerte à l'opérateur", text: 'Avec ses images de preuve ; un humain confirme ou rejette.' },
];

const TEAM = [
  { name: 'Hadil Lajili', role: 'Détection temporelle (M3), données FIgLib, worker de rejeu, MLOps' },
  { name: 'Oumaima Souissi', role: 'Géolocalisation (M5), prévision de propagation (M6), étude de cas Tunisie' },
  { name: 'Wiem Saafi', role: 'Détection de fumée image par image (M2), fausses alarmes (M4), API et plateforme' },
];

function ForestArt() {
  return (
    <svg className="hero-art" viewBox="0 0 520 340" role="img" aria-label="Illustration : forêt de pins sur des collines, une tour de guet et un fin panache de fumée">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fdf3e4" />
          <stop offset="1" stopColor="#f6dfc4" />
        </linearGradient>
      </defs>
      <rect width="520" height="340" fill="url(#sky)" />
      <circle cx="410" cy="78" r="30" fill="#f4b860" opacity="0.8" />
      <path d="M0 230 Q120 150 250 210 T520 190 V340 H0Z" fill="#7fa98d" />
      <path d="M0 265 Q150 205 300 250 T520 240 V340 H0Z" fill="#3f7a57" />
      <path d="M0 300 Q170 260 330 292 T520 285 V340 H0Z" fill="#1f5f3f" />
      {[[40, 262], [70, 255], [105, 262], [150, 250], [190, 258], [230, 248], [300, 262], [345, 252], [380, 262], [430, 250], [470, 258]].map(([x, y]) => (
        <path key={`${x}-${y}`} d={`M${x} ${y - 46} L${x - 15} ${y} H${x + 15}Z`} fill="#174a31" />
      ))}
      <path d="M318 168 q-14 -26 4 -46 q16 -18 2 -44" stroke="#9aa39d" strokeWidth="9" fill="none" strokeLinecap="round" opacity="0.55" />
      <g stroke="#2b2f2c" strokeWidth="3" fill="none">
        <path d="M118 236 L130 150 L142 236" />
        <path d="M122 205 H138 M125 180 H135" />
      </g>
      <rect x="120" y="138" width="20" height="14" fill="#c40012" rx="2" />
      <path d="M140 145 L190 120" stroke="#c40012" strokeWidth="2" strokeDasharray="4 4" />
    </svg>
  );
}

export default function Home() {
  const { theme, toggleTheme } = usePrefs();
  return (
    <div className="public">
      <header className="public-nav">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Flame size={18} />
          </span>
          EmberWatch
        </Link>
        <a href="#probleme" className="nav-link">Le problème</a>
        <a href="#fonctionnement" className="nav-link">Fonctionnement</a>
        <a href="#equipe" className="nav-link">L'équipe</a>
        <button
          type="button"
          className="icon-btn"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
        >
          {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
        </button>
        <Link to="/connexion" className="btn btn-primary">
          Accéder à la plateforme
        </Link>
      </header>

      <section className="hero">
        <div className="hero-inner">
          <div>
            <h1>Protéger les forêts de Tunisie</h1>
            <p>
              EmberWatch repère la fumée d'un départ de feu dans les images des caméras de tour, en
              quelques minutes, et donne à l'opérateur une alerte claire, localisée et vérifiable.
            </p>
            <Link to="/connexion" className="btn btn-primary">
              Accéder à la plateforme <ArrowRight size={18} aria-hidden="true" />
            </Link>
          </div>
          <ForestArt />
        </div>
      </section>

      <section className="section" id="probleme">
        <h2>Le problème</h2>
        <div className="cols-2">
          <div className="card">
            <h3>Le nord-ouest brûle presque chaque été</h3>
            <p>
              Les forêts tunisiennes, surtout de chêne-liège et de pin, se trouvent pour l'essentiel
              dans le nord-ouest : gouvernorats de Jendouba, de Béja et de Bizerte, autour d'Aïn
              Draham et de Tabarka. Les premières minutes après l'allumage sont décisives : une fine
              colonne de fumée se maîtrise avec une petite équipe, un feu découvert une heure plus tard
              demande de gros moyens.
            </p>
            <p className="muted small">Source : cahier des charges du projet, section 1.</p>
          </div>
          <div className="card">
            <h3>Juillet 2023 : Melloula et El Krib</h3>
            <p>
              Pendant la canicule de juillet 2023 (jusqu'à 49 °C relevés dans certaines villes), le
              feu de Melloula, près de Tabarka (Jendouba), détruit environ 450 ha de pin maritime ; le
              village est évacué le 25 juillet. Le feu d'El Krib (Siliana) figure parmi les plus graves
              de l'été.
            </p>
            <p className="muted small">
              Source : étude de cas d'Oumaima (docs/rapport/etude_de_cas.md), d'après la Charte
              internationale Espace et catastrophes majeures et la presse tunisienne.
            </p>
          </div>
        </div>
      </section>

      <section className="section" id="fonctionnement">
        <h2>Comment ça marche</h2>
        <div className="steps">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <div key={title} className="card step">
              <div className="step-icon" aria-hidden="true">
                <Icon size={26} />
              </div>
              <h3>
                {i + 1}. {title}
              </h3>
              <p className="muted small">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <h2>Chiffres clés</h2>
        <div className="grid-stats">
          {KEY_FIGURES.map((f) => (
            <div key={f.label} className="card">
              <div className="keyfig">{f.value}</div>
              <p>{f.label}</p>
              <p className="muted small">{f.source}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section" id="equipe">
        <h2>L'équipe</h2>
        <div className="cols-3">
          {TEAM.map((m) => (
            <div key={m.name} className="card">
              <h3>{m.name}</h3>
              <p className="muted">{m.role}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="notice honest">
          <strong>Prototype évalué sur des données publiques</strong> (FIgLib, caméras de Californie ;
          WildfireSpreadTS, feux de l'ouest des États-Unis), conçu pour un déploiement en Tunisie. Les
          résultats ne sont pas encore mesurés sur des caméras tunisiennes.
        </div>
      </section>

      <footer className="footer">
        EmberWatch · projet de vision par ordinateur, ESPRIM, 2026 · aide à la décision : chaque alerte
        est confirmée ou rejetée par un opérateur.
      </footer>
    </div>
  );
}
