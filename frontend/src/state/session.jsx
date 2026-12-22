import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { getMe, login as apiLogin, logout as apiLogout, onSessionExpired, setAuthToken } from '../api/client.js';
import { Loading } from '../components/ui.jsx';

const SESSION_KEY = 'emberwatch.session';
const PREFS_KEY = 'emberwatch.prefs';

// localStorage may be blocked (private window, previews): every access is guarded.
export function readStored(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

export function writeStored(key, value) {
  try {
    if (value == null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage unavailable: the session only lasts for this page */
  }
}

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [session, setSession] = useState(() => readStored(SESSION_KEY, null));
  const [checking, setChecking] = useState(Boolean(session));
  // true after the API forgot the session (restart): the sign-in page says so
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    onSessionExpired(() => {
      setAuthToken(null);
      setSession((s) => {
        if (s) setExpired(true);
        return null;
      });
      writeStored(SESSION_KEY, null);
    });
    return () => onSessionExpired(() => {});
  }, []);

  useEffect(() => {
    if (!session) return;
    setAuthToken(session.token);
    getMe()
      .then((user) => setSession((s) => (s ? { ...s, user } : s)))
      .catch((error) => {
        // a restarted API forgets its tokens: ask to log in again (onSessionExpired did it)
        if (error.status === 401) {
          setAuthToken(null);
          setSession(null);
          writeStored(SESSION_KEY, null);
          setExpired(true);
        }
      })
      .finally(() => setChecking(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = useCallback(async (username, password) => {
    const result = await apiLogin(username, password);
    setAuthToken(result.token);
    setSession(result);
    writeStored(SESSION_KEY, result);
    setExpired(false);
    return result.user;
  }, []);

  const logout = useCallback(() => {
    apiLogout();
    setAuthToken(null);
    setSession(null);
    writeStored(SESSION_KEY, null);
  }, []);

  // after a profile change: keep the new name, photo... in the stored session
  const updateUser = useCallback((user) => {
    setSession((s) => {
      if (!s) return s;
      const next = { ...s, user: { ...s.user, ...user, photo_version: Date.now() } };
      writeStored(SESSION_KEY, next);
      return next;
    });
  }, []);

  const value = useMemo(
    () => ({
      user: session?.user ?? null,
      isAdmin: session?.user?.role === 'admin',
      checking,
      expired,
      login,
      logout,
      updateUser,
    }),
    [session, checking, expired, login, logout, updateUser],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  return useContext(SessionContext);
}

export function RequireAuth({ children, admin = false }) {
  const { user, isAdmin, checking } = useSession();
  const location = useLocation();
  if (checking) return <Loading variant="spinner" label="Vérification de la session…" />;
  if (!user) return <Navigate to="/connexion" replace state={{ from: location.pathname }} />;
  if (admin && !isAdmin) return <Navigate to="/plateforme" replace state={{ denied: location.pathname }} />;
  return children;
}

// ---------- preferences: theme and sound ----------

const PrefsContext = createContext(null);

function systemTheme() {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

export function PrefsProvider({ children }) {
  const [prefs, setPrefs] = useState(() => ({
    theme: systemTheme(),
    sound: true,
    sidebar: 'expanded',
    ...readStored(PREFS_KEY, {}),
  }));

  useEffect(() => {
    document.documentElement.dataset.theme = prefs.theme;
    writeStored(PREFS_KEY, prefs);
  }, [prefs]);

  const value = useMemo(
    () => ({
      ...prefs,
      toggleTheme: () => setPrefs((p) => ({ ...p, theme: p.theme === 'dark' ? 'light' : 'dark' })),
      toggleSound: () => setPrefs((p) => ({ ...p, sound: !p.sound })),
      toggleSidebar: () =>
        setPrefs((p) => ({ ...p, sidebar: p.sidebar === 'collapsed' ? 'expanded' : 'collapsed' })),
    }),
    [prefs],
  );
  return <PrefsContext.Provider value={value}>{children}</PrefsContext.Provider>;
}

export function usePrefs() {
  return useContext(PrefsContext);
}
