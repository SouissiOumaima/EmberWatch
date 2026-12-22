import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import {
  decideAlert,
  getAlerts,
  getCameras,
  getForecastGrids,
  getForecasts,
  reportDisplay,
  subscribeAlerts,
} from '../api/client.js';
import { useNavigate } from 'react-router-dom';
import { useToast } from '../components/Toasts.jsx';
import { usePrefs, useSession } from './session.jsx';

const LiveContext = createContext(null);
const NEW_FOR_MS = 60_000; // a new alert pulses on the map for one minute

function upsert(list, alert) {
  return [alert, ...list.filter((a) => a.alert_id !== alert.alert_id)];
}

// Short, quiet two-tone chime (Web Audio, no file). Silently skipped if audio is blocked.
function chime() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    [660, 880].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.18);
      gain.gain.exponentialRampToValueAtTime(0.06, ctx.currentTime + i * 0.18 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.18 + 0.16);
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.18);
      osc.stop(ctx.currentTime + i * 0.18 + 0.18);
    });
  } catch {
    /* no audio */
  }
}

function notify(alert) {
  try {
    if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return;
    const n = new Notification('Nouvelle alerte fumée', {
      body: `Caméra ${alert.camera_id} · confiance ${Math.round(alert.confidence * 100)} %`,
      tag: alert.alert_id,
    });
    n.onclick = () => {
      window.focus();
      window.location.assign(`/plateforme/alertes/${alert.alert_id}`);
    };
  } catch {
    /* notifications unavailable */
  }
}

export function LiveProvider({ children }) {
  const { user } = useSession();
  const { sound } = usePrefs();
  const [alerts, setAlerts] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [forecasts, setForecasts] = useState([]);
  const [grids, setGrids] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [connection, setConnection] = useState({ status: 'connecting', attempt: 0 });
  const [newIds, setNewIds] = useState({});
  const known = useRef(new Set());
  // the socket replays the pending alerts on connect: until the first list is loaded, an alert
  // is not « new » (no toast, no chime, no latency report for alerts already there)
  const loaded = useRef(false);
  const soundRef = useRef(sound);
  soundRef.current = sound;
  const toast = useToast();
  const navigate = useNavigate();
  const announce = useRef(null);
  // the toast waits for the next paint, so that the alert card itself shows first
  announce.current = (alert) =>
    window.requestAnimationFrame(() =>
      window.setTimeout(() => {
        // the alert card has been painted: its display time feeds the health page
        reportDisplay(alert.alert_id, Date.now());
        toast({
            tone: 'alert',
            title: 'Nouvelle alerte fumée',
            description: `Caméra ${alert.camera_id} · confiance ${Math.round(alert.confidence * 100)} %`,
            action: {
              label: 'Voir le détail',
              onClick: () => navigate(`/plateforme/alertes/${alert.alert_id}`),
            },
          });
      }, 0),
    );

  const reloadAlerts = useCallback(
    () =>
      getAlerts()
        .then((list) => {
          list.forEach((a) => known.current.add(a.alert_id));
          loaded.current = true;
          setAlerts(list);
        })
        .catch((e) => setError(e.message)),
    [],
  );

  const reloadCameras = useCallback(
    () =>
      getCameras()
        .then(setCameras)
        .catch((e) => setError(e.message)),
    [],
  );

  useEffect(() => {
    if (!user) return undefined;
    Promise.all([
      reloadAlerts(),
      reloadCameras(),
      getForecasts()
        .then((list) => {
          setForecasts(list);
          return getForecastGrids(list);
        })
        .then(setGrids)
        .catch((e) => setError(e.message)),
    ]).finally(() => setLoading(false));
    return subscribeAlerts(
      (alert) => {
        const isNew = loaded.current && !known.current.has(alert.alert_id);
        known.current.add(alert.alert_id);
        setAlerts((list) => upsert(list, alert));
        if (isNew && alert.status === 'PENDING_CONFIRMATION') {
          setNewIds((ids) => ({ ...ids, [alert.alert_id]: Date.now() }));
          if (soundRef.current) chime();
          notify(alert);
          announce.current(alert);
        }
      },
      (state) => {
        setConnection({ ...state, since: Date.now() });
        // back online: the error of the outage is stale, and alerts decided or created
        // meanwhile are only in the backend, so reload the list
        if (state.status === 'open') {
          setError(null);
          reloadAlerts();
        }
      },
    );
  }, [user, reloadAlerts, reloadCameras]);

  // forget the "new" flag after a minute
  useEffect(() => {
    const timer = setInterval(() => {
      const now = Date.now();
      setNewIds((ids) => {
        const kept = Object.fromEntries(Object.entries(ids).filter(([, t]) => now - t < NEW_FOR_MS));
        return Object.keys(kept).length === Object.keys(ids).length ? ids : kept;
      });
    }, 5000);
    return () => clearInterval(timer);
  }, []);

  const decide = useCallback(
    async (alertId, decision, details = {}) => {
      const updated = await decideAlert(alertId, decision, {
        ...details,
        operator: user?.username ?? null,
      });
      setAlerts((list) => upsert(list, updated));
      return updated;
    },
    [user],
  );

  const value = useMemo(
    () => ({
      alerts,
      cameras,
      forecasts,
      grids,
      loading,
      error,
      connection,
      newIds,
      decide,
      reloadAlerts,
      reloadCameras,
      clearError: () => setError(null),
    }),
    [alerts, cameras, forecasts, grids, loading, error, connection, newIds, decide, reloadAlerts, reloadCameras],
  );
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive() {
  return useContext(LiveContext);
}

export function requestNotifications() {
  try {
    if (typeof Notification !== 'undefined' && Notification.permission === 'default') {
      return Notification.requestPermission();
    }
  } catch {
    /* unavailable */
  }
  return Promise.resolve(typeof Notification === 'undefined' ? 'denied' : Notification.permission);
}
