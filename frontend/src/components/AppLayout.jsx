import { useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Bell,
  BellOff,
  Camera,
  CircleHelp,
  Flame,
  LayoutDashboard,
  LineChart,
  ListChecks,
  LogOut,
  MapPinned,
  Moon,
  Sun,
  Users,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { USE_MOCKS } from '../api/client.js';
import { requestNotifications, useLive } from '../state/live.jsx';
import { usePrefs, useSession } from '../state/session.jsx';
import { ConnectionIndicator, Modal, Notice } from './ui.jsx';

export const SHORTCUTS = [
  ['C', "Confirmer l'alerte sélectionnée"],
  ['R', "Rejeter l'alerte sélectionnée (motif M4 obligatoire)"],
  ['↑ ↓', 'Alerte précédente / suivante dans la file'],
  ['← →', 'Image de preuve précédente / suivante'],
  ['Entrée', "Ouvrir le détail de l'alerte sélectionnée"],
  ['?', 'Afficher ou masquer cette aide'],
];

function NavItem({ to, icon: Icon, children, count, end }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
      <Icon size={18} aria-hidden="true" />
      {children}
      {count > 0 && (
        <span className="nav-count" aria-label={`${count} en attente`}>
          {count}
        </span>
      )}
    </NavLink>
  );
}

export default function AppLayout() {
  const { user, isAdmin, logout } = useSession();
  const { theme, toggleTheme, sound, toggleSound } = usePrefs();
  const { connection, alerts, error } = useLive();
  const [help, setHelp] = useState(false);
  const [permission, setPermission] = useState(() =>
    typeof Notification === 'undefined' ? 'denied' : Notification.permission,
  );
  const navigate = useNavigate();
  const pending = alerts.filter((a) => a.status === 'PENDING_CONFIRMATION').length;

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest('input, textarea, select')) return;
      if (e.key === '?') setHelp((h) => !h);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div className="app">
      <nav className="sidebar" aria-label="Navigation principale">
        <NavLink to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <Flame size={18} />
          </span>
          EmberWatch
        </NavLink>
        <span className="nav-section">Surveillance</span>
        <NavItem to="/plateforme" icon={LayoutDashboard} count={pending} end>
          Tableau de bord
        </NavItem>
        <NavItem to="/plateforme/alertes" icon={ListChecks}>
          Alertes
        </NavItem>
        <NavItem to="/plateforme/cameras" icon={Camera}>
          Caméras
        </NavItem>
        <NavItem to="/plateforme/tunisie" icon={MapPinned}>
          Tunisie
        </NavItem>
        {isAdmin && (
          <>
            <span className="nav-section">Administration</span>
            <NavItem to="/plateforme/analyse" icon={LineChart}>
              Analyse
            </NavItem>
            <NavItem to="/plateforme/utilisateurs" icon={Users}>
              Utilisateurs
            </NavItem>
          </>
        )}
      </nav>
      <div className="main">
        <header className="topbar">
          <span className="topbar-title">Plateforme de l'opérateur</span>
          <ConnectionIndicator state={connection} />
          {permission !== 'granted' && permission !== 'denied' && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => requestNotifications().then(setPermission)}
            >
              <Bell size={16} aria-hidden="true" /> Activer les notifications
            </button>
          )}
          {permission === 'denied' && (
            <span className="muted small" title="Notifications bloquées par le navigateur">
              <BellOff size={16} aria-hidden="true" />
            </span>
          )}
          <button
            type="button"
            className="icon-btn"
            onClick={toggleSound}
            aria-pressed={sound}
            aria-label={sound ? 'Couper le son des nouvelles alertes' : 'Activer le son des nouvelles alertes'}
            title={sound ? 'Son activé' : 'Son coupé'}
          >
            {sound ? <Volume2 size={18} /> : <VolumeX size={18} />}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
            title={theme === 'dark' ? 'Mode clair' : 'Mode sombre'}
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => setHelp(true)}
            aria-label="Aide et raccourcis clavier"
            title="Aide (?)"
          >
            <CircleHelp size={18} />
          </button>
          <span className="user-chip">
            <strong>{user?.name}</strong>
            <span className={`badge ${isAdmin ? 'badge-info' : 'badge-ok'}`}>
              {isAdmin ? 'Admin' : 'Opérateur'}
            </span>
          </span>
          <button
            type="button"
            className="icon-btn"
            onClick={() => {
              logout();
              navigate('/connexion');
            }}
            aria-label="Se déconnecter"
            title="Se déconnecter"
          >
            <LogOut size={18} />
          </button>
        </header>
        <main className="content" id="contenu">
          {USE_MOCKS && (
            <Notice kind="warning">
              Mode démonstration : données fictives intégrées au tableau de bord, sans serveur.
            </Notice>
          )}
          {error && <Notice kind="error">{error}</Notice>}
          <Outlet />
        </main>
      </div>
      {help && (
        <Modal title="Aide et raccourcis clavier" onClose={() => setHelp(false)}>
          <table>
            <tbody>
              {SHORTCUTS.map(([key, text]) => (
                <tr key={key}>
                  <td>
                    <kbd>{key}</kbd>
                  </td>
                  <td>{text}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small" style={{ marginTop: '0.8rem' }}>
            Une nouvelle alerte déclenche une notification du navigateur (si elle est autorisée) et
            un son discret, que l'on peut couper avec l'icône du haut-parleur. Chaque alerte reste en
            attente jusqu'à la décision d'un opérateur : le système ne déclenche rien seul.
          </p>
        </Modal>
      )}
    </div>
  );
}
