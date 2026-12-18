import { useCallback, useEffect, useMemo, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  BellOff,
  Camera,
  ChevronRight,
  CircleHelp,
  Flame,
  Home,
  Keyboard,
  LayoutDashboard,
  LineChart,
  ListChecks,
  LogOut,
  MapPinned,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Siren,
  Sun,
  Users,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { USE_MOCKS } from '../api/client.js';
import { requestNotifications, useLive } from '../state/live.jsx';
import { usePrefs, useSession } from '../state/session.jsx';
import { initials } from '../utils/accounts.js';
import CommandPalette from './CommandPalette.jsx';
import { PageTransition } from './motion.jsx';
import { ConnectionIndicator, Modal, Notice } from './ui.jsx';

export const SHORTCUTS = [
  ['Ctrl K', 'Palette de commandes : aller à une page, ouvrir une alerte'],
  ['C', "Confirmer l'alerte sélectionnée"],
  ['R', "Rejeter l'alerte sélectionnée (motif M4 obligatoire)"],
  ['↑ ↓', 'Alerte précédente / suivante dans la file'],
  ['← →', 'Image de preuve précédente / suivante'],
  ['Entrée', "Ouvrir le détail de l'alerte sélectionnée"],
  ['[', 'Replier ou déplier le menu'],
  ['?', 'Afficher ou masquer cette aide'],
];

const PAGES = [
  { to: '/plateforme', label: 'Tableau de bord', icon: LayoutDashboard, end: true, keywords: 'carte file accueil' },
  { to: '/plateforme/alertes', label: 'Alertes', icon: ListChecks, keywords: 'historique csv export' },
  { to: '/plateforme/cameras', label: 'Caméras', icon: Camera, keywords: 'tours réseau' },
  { to: '/plateforme/tunisie', label: 'Tunisie', icon: MapPinned, keywords: 'forêts zones étude' },
  { to: '/plateforme/analyse', label: 'Analyse', icon: LineChart, admin: true, keywords: 'statistiques motifs' },
  { to: '/plateforme/utilisateurs', label: 'Utilisateurs', icon: Users, admin: true, keywords: 'comptes rôles validation' },
];

function pageTitle(pathname) {
  if (/^\/plateforme\/alertes\/[^/]+/.test(pathname)) return ['Alertes', "Détail de l'alerte"];
  const page = [...PAGES].reverse().find((p) => pathname.startsWith(p.to));
  return [page?.label ?? 'Tableau de bord'];
}

function useNarrow(query = '(max-width: 1200px) and (min-width: 821px)') {
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.(query);
    if (!media) return undefined;
    const onChange = () => setNarrow(media.matches);
    media.addEventListener('change', onChange);
    return () => media.removeEventListener('change', onChange);
  }, [query]);
  return narrow;
}

function NavItem({ to, icon: Icon, children, count, end, collapsed }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
      title={collapsed ? children : undefined}
    >
      <Icon size={18} aria-hidden="true" />
      <span className="nav-label">{children}</span>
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
  const { theme, toggleTheme, sound, toggleSound, sidebar, toggleSidebar: togglePref } = usePrefs();
  const narrow = useNarrow();
  const [openOnNarrow, setOpenOnNarrow] = useState(false);
  const { connection, alerts, error } = useLive();
  const [help, setHelp] = useState(false);
  const [palette, setPalette] = useState(false);
  const [permission, setPermission] = useState(() =>
    typeof Notification === 'undefined' ? 'denied' : Notification.permission,
  );
  const navigate = useNavigate();
  const { pathname } = useLocation();
  // below 1200 px the menu folds to icons by itself; the button then opens it for the session
  const collapsed = narrow ? !openOnNarrow : sidebar === 'collapsed';
  const toggleSidebar = useCallback(() => {
    if (narrow) setOpenOnNarrow((open) => !open);
    else togglePref();
  }, [narrow, togglePref]);
  const pendingAlerts = alerts.filter((a) => a.status === 'PENDING_CONFIRMATION');
  const pending = pendingAlerts.length;
  const pages = PAGES.filter((p) => !p.admin || isAdmin);
  const [section, detail] = pageTitle(pathname);

  const signOut = () => {
    logout();
    navigate('/connexion');
  };

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPalette((open) => !open);
        return;
      }
      if (e.target.closest('input, textarea, select, [contenteditable]')) return;
      if (e.key === '?') setHelp((h) => !h);
      if (e.key === '[') toggleSidebar();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [toggleSidebar]);

  const commands = useMemo(
    () => [
      ...pages.map((p) => ({
        id: `page-${p.to}`,
        group: 'Pages',
        label: p.label,
        icon: p.icon,
        keywords: p.keywords,
        run: () => navigate(p.to),
      })),
      ...pendingAlerts.slice(0, 8).map((a) => ({
        id: `alert-${a.alert_id}`,
        group: 'Alertes en attente',
        label: `Alerte caméra ${a.camera_id}`,
        hint: `confiance ${Math.round(a.confidence * 100)} %`,
        icon: Siren,
        keywords: 'alerte fumée',
        run: () => navigate(`/plateforme/alertes/${a.alert_id}`),
      })),
      {
        id: 'theme',
        group: 'Actions',
        label: theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre',
        icon: theme === 'dark' ? Sun : Moon,
        keywords: 'thème sombre clair',
        run: toggleTheme,
      },
      {
        id: 'sound',
        group: 'Actions',
        label: sound ? 'Couper le son des alertes' : 'Activer le son des alertes',
        icon: sound ? VolumeX : Volume2,
        keywords: 'son bruit',
        run: toggleSound,
      },
      {
        id: 'sidebar',
        group: 'Actions',
        label: collapsed ? 'Déplier le menu' : 'Replier le menu',
        icon: collapsed ? PanelLeftOpen : PanelLeftClose,
        hint: '[',
        run: toggleSidebar,
      },
      { id: 'help', group: 'Actions', label: 'Raccourcis clavier', icon: Keyboard, hint: '?', run: () => setHelp(true) },
      { id: 'home', group: 'Actions', label: "Page d'accueil publique", icon: Home, run: () => navigate('/') },
      { id: 'logout', group: 'Actions', label: 'Se déconnecter', icon: LogOut, keywords: 'quitter', run: signOut },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pages.length, pendingAlerts, theme, sound, collapsed, isAdmin, toggleSidebar],
  );

  return (
    <div className={`app${collapsed ? ' collapsed' : ''}`}>
      <a href="#contenu" className="skip-link">
        Aller au contenu
      </a>
      <nav className="sidebar" aria-label="Navigation principale">
        <div className="sidebar-head">
          <NavLink to="/" className="brand" title="EmberWatch : page d'accueil">
            <span className="brand-mark" aria-hidden="true">
              <Flame size={18} />
            </span>
            <span className="brand-name">EmberWatch</span>
          </NavLink>
          <button
            type="button"
            className="icon-btn collapse-btn"
            onClick={toggleSidebar}
            aria-label={collapsed ? 'Déplier le menu' : 'Replier le menu'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Déplier le menu ([)' : 'Replier le menu ([)'}
          >
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        </div>
        <button type="button" className="cmdk-trigger" onClick={() => setPalette(true)} title="Rechercher (Ctrl K)">
          <Search size={16} aria-hidden="true" />
          <span className="nav-label">Rechercher…</span>
          <kbd>Ctrl K</kbd>
        </button>
        <span className="nav-section">Surveillance</span>
        {pages
          .filter((p) => !p.admin)
          .map((p) => (
            <NavItem key={p.to} to={p.to} icon={p.icon} end={p.end} collapsed={collapsed} count={p.end ? pending : 0}>
              {p.label}
            </NavItem>
          ))}
        {isAdmin && (
          <>
            <span className="nav-section">Administration</span>
            <span className="nav-divider" aria-hidden="true" />
            {pages
              .filter((p) => p.admin)
              .map((p) => (
                <NavItem key={p.to} to={p.to} icon={p.icon} collapsed={collapsed}>
                  {p.label}
                </NavItem>
              ))}
          </>
        )}
        <div className="sidebar-foot">
          <button type="button" className="nav-link as-button" onClick={() => setHelp(true)} title={collapsed ? 'Aide (?)' : undefined}>
            <CircleHelp size={18} aria-hidden="true" />
            <span className="nav-label">Aide et raccourcis</span>
          </button>
          <button type="button" className="nav-link as-button" onClick={signOut} title={collapsed ? 'Se déconnecter' : undefined}>
            <LogOut size={18} aria-hidden="true" />
            <span className="nav-label">Se déconnecter</span>
          </button>
        </div>
      </nav>
      <div className="main">
        <header className="topbar">
          <span className="topbar-title">
            {detail ? (
              <>
                {section} <ChevronRight size={14} aria-hidden="true" /> <strong>{detail}</strong>
              </>
            ) : (
              <strong>{section}</strong>
            )}
          </span>
          <ConnectionIndicator state={connection} />
          {permission !== 'granted' && permission !== 'denied' && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => requestNotifications().then(setPermission)}
              aria-label="Activer les notifications"
              title="Activer les notifications du navigateur"
            >
              <Bell size={15} aria-hidden="true" /> <span className="hide-narrow">Activer les notifications</span>
            </button>
          )}
          {permission === 'denied' && (
            <span className="icon-btn" title="Notifications bloquées par le navigateur" aria-label="Notifications bloquées par le navigateur" role="img">
              <BellOff size={17} />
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
          <span className="user-chip">
            <span className="avatar" aria-hidden="true">
              {initials(user?.name)}
            </span>
            <span className="user-meta">
              <strong>{user?.name}</strong>
              <span className="muted">{isAdmin ? 'Administration' : 'Opérateur'}</span>
            </span>
          </span>
        </header>
        <main className="content" id="contenu" tabIndex={-1}>
          {USE_MOCKS && (
            <Notice kind="warning">
              Mode démonstration : données fictives intégrées au tableau de bord, sans serveur.
            </Notice>
          )}
          {error && <Notice kind="error">{error}</Notice>}
          <PageTransition routeKey={pathname}>
            <Outlet />
          </PageTransition>
        </main>
      </div>
      {palette && <CommandPalette commands={commands} onClose={() => setPalette(false)} />}
      {help && (
        <Modal title="Aide et raccourcis clavier" onClose={() => setHelp(false)}>
          <table className="shortcuts">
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
            Une nouvelle alerte déclenche une notification dans la page, une notification du
            navigateur (si elle est autorisée) et un son discret, que l'on peut couper avec l'icône du
            haut-parleur. Chaque alerte reste en attente jusqu'à la décision d'un opérateur : le
            système ne déclenche rien seul.
          </p>
        </Modal>
      )}
    </div>
  );
}
