// Replay: a time slider that plays back the recorded alerts (reception, then decision) as the
// control room saw them, with play / pause and speed.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';
import { getAlertsTimeline } from '../api/client.js';
import LiveMap from '../components/LiveMap.jsx';
import { EmptyState, Loading, Notice, PageHeader, StatusBadge } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { count, formatDateTime, utcClock } from '../utils/platform.js';
import { SPEEDS, advance, replayEvents, stateAt, timeBounds } from '../utils/replay.js';

const TICK_MS = 100;
const EVENT_LABELS = {
  received: 'reçue',
  CONFIRMED: 'confirmée',
  DISMISSED: 'rejetée',
};

// Server times in UTC, as on every other page (not the hour of the PC).
const clock = (t) => utcClock(t);

export default function Replay() {
  const { alerts, cameras } = useLive();
  const [timeline, setTimeline] = useState(null);
  const [error, setError] = useState('');
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(10);
  const timer = useRef(null);

  useEffect(() => {
    getAlertsTimeline()
      .then((list) => setTimeline(list.filter((e) => e.received_at)))
      .catch((e) => setError(e.message));
  }, []);

  const bounds = useMemo(() => (timeline ? timeBounds(timeline) : null), [timeline]);
  useEffect(() => {
    if (bounds) setT(bounds.start);
  }, [bounds]);

  useEffect(() => {
    if (!playing || !bounds) return undefined;
    timer.current = setInterval(() => {
      setT((now) => {
        const next = advance(now, TICK_MS, speed, bounds.end);
        if (next >= bounds.end) setPlaying(false);
        return next;
      });
    }, TICK_MS);
    return () => clearInterval(timer.current);
  }, [playing, speed, bounds]);

  const byId = useMemo(() => Object.fromEntries(alerts.map((a) => [a.alert_id, a])), [alerts]);
  const visible = timeline ? stateAt(timeline, t) : [];
  const shown = visible
    .map((e) => byId[e.alert_id] && { ...byId[e.alert_id], status: e.status })
    .filter(Boolean);
  const events = timeline ? replayEvents(timeline).filter((e) => e.at <= t) : [];
  const allPoints = timeline
    ? timeline.map((e) => byId[e.alert_id]?.location).filter(Boolean).map((l) => [l.lat, l.lon])
    : [];

  const header = (
    <PageHeader
      title="Rejeu"
      subtitle="Rejoue les alertes enregistrées par le serveur, à l'heure où la salle les a reçues et décidées."
    />
  );
  if (error) {
    return (
      <>
        {header}
        <Notice kind="warning">{error}</Notice>
      </>
    );
  }
  if (!timeline) return <Loading />;
  if (!bounds) {
    return (
      <>
        {header}
        <EmptyState title="Rien à rejouer">
          Aucune alerte n'a encore été reçue par ce serveur (le mode mémoire repart de zéro à chaque
          démarrage).
        </EmptyState>
      </>
    );
  }

  const span = Math.max(bounds.end - bounds.start, 1);
  return (
    <>
      {header}
      <div className="card replay-controls" data-tour="replay">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            if (t >= bounds.end) setT(bounds.start);
            setPlaying((p) => !p);
          }}
          aria-label={playing ? 'Pause' : 'Lecture'}
        >
          {playing ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
          {playing ? 'Pause' : 'Lecture'}
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => {
            setPlaying(false);
            setT(bounds.start);
          }}
          aria-label="Revenir au début"
          title="Revenir au début"
        >
          <RotateCcw size={18} />
        </button>
        <div className="replay-slider">
          <input
            type="range"
            min={bounds.start}
            max={bounds.end}
            step={1000}
            value={t}
            onChange={(e) => setT(Number(e.target.value))}
            aria-label="Instant rejoué"
            aria-valuetext={formatDateTime(new Date(t).toISOString())}
            style={{ '--progress': `${((t - bounds.start) / span) * 100}%` }}
          />
          <div className="replay-times small muted">
            <span>{clock(bounds.start)}</span>
            <strong className="replay-now">{formatDateTime(new Date(t).toISOString())}</strong>
            <span>{clock(bounds.end)}</span>
          </div>
        </div>
        <label className="replay-speed">
          <span className="small muted">Vitesse</span>
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                × {s}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="replay-grid">
        <div className="card map-card">
          <LiveMap alerts={shown} cameras={cameras.filter((c) => shown.some((a) => a.camera_id === c.camera_id))} points={allPoints.length ? allPoints : null} />
        </div>
        <div className="card replay-log">
          <h2>Journal rejoué</h2>
          {events.length === 0 ? (
            <p className="muted small">Lancez la lecture : les événements s'affichent au fil du temps.</p>
          ) : (
            <ol>
              {[...events].reverse().map((e) => (
                <li key={`${e.alert.alert_id}-${e.kind}`}>
                  <span className="muted small">{clock(e.at)}</span>
                  <span>
                    {e.alert.camera_id} {EVENT_LABELS[e.kind]}
                  </span>
                  {e.kind !== 'received' && <StatusBadge status={e.kind} />}
                </li>
              ))}
            </ol>
          )}
          <p className="muted small">
            {count(shown.length, "alerte à l'écran", "alertes à l'écran")} · {count(timeline.length, 'enregistrée', 'enregistrées')}. Heures de la
            plateforme (réception, décision), pas celles des caméras.
          </p>
        </div>
      </div>
    </>
  );
}
