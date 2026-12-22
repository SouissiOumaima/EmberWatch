import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import {
  ArrowRight,
  BellRing,
  Cctv,
  Filter,
  Info,
  MapPin,
  Moon,
  ScanSearch,
  ShieldCheck,
  Sun,
} from 'lucide-react';
import FlagEmblem from '../components/FlagEmblem.jsx';
import HeroScene from '../components/HeroScene.jsx';
import { Counter, EASE, Reveal, Typewriter } from '../components/motion.jsx';
import { usePrefs } from '../state/session.jsx';
import { SaherMark } from '../components/brand/SaherLogo.jsx';
import GhabaTeam from '../components/brand/GhabaTeam.jsx';
import { LATENCY_REFERENCE, latencySourceText } from '../utils/latency.js';
import { HOME_TITLE } from '../utils/pageTitle.js';

const decimal = (digits) => (n) =>
  n.toLocaleString('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits });

// Every figure below comes from a file of the repository (source shown on hover or focus).
const KEY_FIGURES = [
  {
    value: 0.837,
    format: decimal(3),
    suffix: '',
    unit: 'mAP@0,5',
    label: 'Précision moyenne du détecteur de fumée image par image (test D-Fire)',
    source: 'Test D-Fire, 4 306 images (fiche du modèle M2)',
  },
  {
    value: 72,
    format: (n) => `−${Math.round(n)}`,
    suffix: ' %',
    unit: 'de fausses alarmes',
    label: 'grâce à la règle de persistance « 2 sur 5 » du détecteur image par image',
    source: 'FIgLib test, 85,5 → 23,9 fausses alarmes par caméra-jour',
  },
  {
    value: LATENCY_REFERENCE.maxMs,
    format: (n) => `${Math.round((n * LATENCY_REFERENCE.minMs) / LATENCY_REFERENCE.maxMs)}–${Math.round(n)}`,
    suffix: ' ms',
    unit: 'de latence',
    label: "entre l'image traitée et l'alerte à l'écran",
    source:
      latencySourceText() +
      " La page Santé affiche aussi, en direct, la seule partie serveur → écran, plus courte.",
  },
];

const STEPS = [
  { icon: Cctv, title: 'Caméra de tour', text: 'Une image par minute, depuis un point haut.' },
  { icon: ScanSearch, title: 'Le détecteur repère la fumée', text: "YOLO découpe l'image en tuiles pour voir les fumées lointaines." },
  { icon: Filter, title: 'Fausses alarmes filtrées', text: 'La fumée doit persister ; nuages, brume et reflets sont écartés.' },
  { icon: MapPin, title: 'Localisation', text: 'Le cap de la caméra et le relief donnent une position et son incertitude.' },
  { icon: BellRing, title: "Alerte à l'opérateur", text: 'Avec ses images de preuve ; un humain confirme ou rejette.' },
];

const TEAM = [
  { name: 'Hadil Lajili', initials: 'HL', role: 'Détection temporelle (M3), données FIgLib, worker de rejeu, MLOps' },
  { name: 'Oumaima Souissi', initials: 'OS', role: 'Géolocalisation (M5), prévision de propagation (M6), étude de cas Tunisie' },
  { name: 'Wiem Saafi', initials: 'WS', role: 'Détection de fumée image par image (M2), fausses alarmes (M4), API et plateforme' },
];

function PublicNav() {
  const { theme, toggleTheme } = usePrefs();
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const onScroll = () => setCompact(window.scrollY > 24);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  return (
    <header className={`public-nav${compact ? ' compact' : ''}`}>
      <div className="public-nav-inner">
        <Link to="/" className="brand">
          <SaherMark size={30} className="brand-svg" />
          <span className="brand-name">Saher</span>
        </Link>
        <nav className="public-links" aria-label="Sections de la page">
          <a href="#probleme">Le problème</a>
          <a href="#fonctionnement">Fonctionnement</a>
          <a href="#chiffres">Chiffres clés</a>
          <a href="#equipe">L'équipe</a>
        </nav>
        <button
          type="button"
          className="icon-btn"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
        >
          {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
        </button>
        <Link to="/connexion" className="btn btn-ghost nav-login">
          Se connecter
        </Link>
        <Link to="/connexion" className="btn btn-primary">
          Accéder à la plateforme
        </Link>
      </div>
    </header>
  );
}

function Hero() {
  const still = useReducedMotion();
  const [typed, setTyped] = useState(false);
  const after = (delay) => ({
    initial: still ? false : { opacity: 0, y: 10 },
    animate: typed || still ? { opacity: 1, y: 0 } : { opacity: 0, y: 10 },
    transition: { duration: 0.7, delay, ease: EASE },
  });
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-inner">
        <div className="hero-copy">
          <motion.span
            className="eyebrow"
            initial={still ? false : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: EASE }}
          >
            <FlagEmblem size={16} /> Conçu pour les forêts de Tunisie
          </motion.span>
          <h1 id="hero-title">
            <Typewriter text={HOME_TITLE} onDone={() => setTyped(true)} />
          </h1>
          <motion.p className="hero-lead" {...after(0)}>
            Saher, la plateforme du projet EmberWatch, repère la fumée d'un départ de feu dans les
            images des caméras de tour, en quelques minutes, et donne à l'opérateur une alerte claire,
            localisée et vérifiable.
          </motion.p>
          <motion.div className="hero-actions" {...after(0.12)}>
            <Link to="/connexion" className="btn btn-primary btn-lg">
              Accéder à la plateforme <ArrowRight size={18} aria-hidden="true" />
            </Link>
            <a href="#fonctionnement" className="btn btn-lg">
              Comment ça marche
            </a>
          </motion.div>
          <motion.p className="hero-note" {...after(0.24)}>
            <ShieldCheck size={16} aria-hidden="true" /> Aide à la décision : chaque alerte est
            confirmée ou rejetée par un opérateur.
          </motion.p>
        </div>
        <HeroScene />
      </div>
    </section>
  );
}

function HowItWorks() {
  const still = useReducedMotion();
  return (
    <section className="section" id="fonctionnement" aria-labelledby="how-title">
      <Reveal className="section-head">
        <span className="kicker">Fonctionnement</span>
        <h2 id="how-title">Comment ça marche</h2>
        <p className="muted">De l'image de la caméra à la décision de l'opérateur, en cinq étapes.</p>
      </Reveal>
      <ol className="steps">
        <motion.span
          className="steps-line"
          aria-hidden="true"
          initial={still ? false : { '--progress': 0 }}
          whileInView={{ '--progress': 1 }}
          viewport={{ once: true, margin: '0px 0px -20% 0px' }}
          transition={{ duration: 1.5, ease: EASE, delay: 0.15 }}
        />
        {STEPS.map(({ icon: Icon, title, text }, i) => (
          <Reveal as="li" key={title} className="step" delay={0.15 + i * 0.17}>
            <div className="step-icon" aria-hidden="true">
              <Icon size={22} />
            </div>
            <span className="step-index">Étape {i + 1}</span>
            <h3>{title}</h3>
            <p className="muted small">{text}</p>
          </Reveal>
        ))}
      </ol>
    </section>
  );
}

function KeyFigures() {
  return (
    <section className="section" id="chiffres" aria-labelledby="figures-title">
      <Reveal className="section-head">
        <span className="kicker">Résultats mesurés</span>
        <h2 id="figures-title">Chiffres clés</h2>
        <p className="muted">Survolez ou touchez une carte pour voir d'où vient le chiffre.</p>
      </Reveal>
      <div className="figures">
        {KEY_FIGURES.map((f, i) => (
          <Reveal key={f.label} delay={i * 0.1}>
            <div className="card card-hover figure-card" tabIndex={0} aria-describedby={`source-${i}`}>
              <div className="keyfig">
                <Counter value={f.value} format={f.format} />
                {f.suffix}
              </div>
              <div className="keyfig-unit">{f.unit}</div>
              <p className="muted">{f.label}</p>
              <span className="tooltip" role="tooltip" id={`source-${i}`}>
                Source : {f.source}
              </span>
            </div>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

export default function Home() {
  return (
    <div className="public">
      <a href="#probleme" className="skip-link">
        Aller au contenu
      </a>
      <div className="public-bg" aria-hidden="true" />
      <PublicNav />
      <Hero />

      <section className="section" id="probleme" aria-labelledby="problem-title">
        <Reveal className="section-head">
          <span className="kicker">Le problème</span>
          <h2 id="problem-title">Les premières minutes décident de tout</h2>
        </Reveal>
        <div className="cols-2">
          <Reveal className="card card-hover">
            <h3>Le nord-ouest brûle presque chaque été</h3>
            <p>
              Les forêts tunisiennes, surtout de chêne-liège et de pin, se trouvent pour l'essentiel
              dans le nord-ouest : gouvernorats de Jendouba, de Béja et de Bizerte, autour d'Aïn
              Draham et de Tabarka. Une fine colonne de fumée se maîtrise avec une petite équipe ; un
              feu découvert une heure plus tard demande de gros moyens.
            </p>
            <p className="muted small">Source : cahier des charges du projet, section 1.</p>
          </Reveal>
          <Reveal className="card card-hover" delay={0.1}>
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
          </Reveal>
        </div>
      </section>

      <HowItWorks />
      <KeyFigures />

      <section className="section" id="equipe" aria-labelledby="team-title">
        <Reveal className="section-head">
          <span className="kicker">L'équipe</span>
          <h2 id="team-title">Ghaba Team : trois membres, un système</h2>
        </Reveal>
        <Reveal className="team-banner">
          <GhabaTeam size={72} />
          <p className="muted">
            <strong>Ghaba Team</strong> (« ghaba », la forêt) : trois sapins pour Hadil, Oumaima et
            Wiem, sous l'étoile du drapeau.
          </p>
        </Reveal>
        <div className="cols-3">
          {TEAM.map((m, i) => (
            <Reveal key={m.name} className="card card-hover team-card" delay={i * 0.08}>
              <span className="avatar avatar-lg" aria-hidden="true">
                {m.initials}
              </span>
              <div>
                <h3>{m.name}</h3>
                <p className="muted small">{m.role}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="section" aria-labelledby="transparency-title">
        <Reveal className="transparency">
          <span className="transparency-icon" aria-hidden="true">
            <Info size={20} />
          </span>
          <div>
            <h2 id="transparency-title">Transparence</h2>
            <p>
              Validé sur des données publiques (FIgLib, Californie ; WildfireSpreadTS, ouest des
              États-Unis). Prochaine étape : caméras en Tunisie.
            </p>
          </div>
        </Reveal>
      </section>

      <section className="section">
        <Reveal className="cta">
          <h2>Voir la plateforme en action</h2>
          <p>Alertes en direct, images de preuve, décision en un clic.</p>
          <Link to="/connexion" className="btn btn-primary btn-lg">
            Accéder à la plateforme <ArrowRight size={18} aria-hidden="true" />
          </Link>
        </Reveal>
      </section>

      <footer className="footer">
        <span className="brand-mini">
          <SaherMark size={20} /> Saher
        </span>
        <span className="brand-mini">
          <GhabaTeam size={20} title="Ghaba Team" /> Ghaba Team · projet EmberWatch
        </span>
        <span>Projet de vision par ordinateur, ESPRIM, 2026.</span>
        <span>Aide à la décision : chaque alerte est confirmée ou rejetée par un opérateur.</span>
      </footer>
    </div>
  );
}
