// Admin – system health: measured values only (server clock and dashboard reports).
import { useEffect, useState } from 'react';
import { Activity, Bell, Clock, Gauge, Radio, TriangleAlert } from 'lucide-react';
import { getSystemHealth } from '../api/client.js';
import { Loading, Notice, PageHeader, StatCard } from '../components/ui.jsx';
import { count, formatDateTime, utcHourLabel } from '../utils/platform.js';
import { LATENCY_REFERENCE, latencyRangeText } from '../utils/latency.js';
import { reasonText, workerStatusSummary } from '../utils/workerStatus.js';

export function formatUptime(seconds) {
  const s = Math.floor(seconds);
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d) return `${d} j ${h} h`;
  if (h) return `${h} h ${String(m).padStart(2, '0')} min`;
  return `${m} min ${String(s % 60).padStart(2, '0')} s`;
}

const REFRESH_MS = 5000;

export default function Health() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    const load = () =>
      getSystemHealth()
        .then((h) => alive && (setHealth(h), setError('')))
        .catch((e) => alive && setError(e.message));
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const header = (
    <PageHeader title="Santé du système" subtitle={`Mesures du serveur Saher, rafraîchies toutes les ${REFRESH_MS / 1000} s.`} />
  );
  if (error && !health) {
    return (
      <>
        {header}
        <Notice kind="warning">{error}</Notice>
      </>
    );
  }
  if (!health) return <Loading variant="cards" />;
  const lat = health.display_latency_ms;
  const worker = health.worker_status;
  const peak = Math.max(1, ...health.alerts_per_hour.map((h) => h.count));
  const ms = (v) => `${Math.round(v)} ms`;

  return (
    <>
      {header}
      {error && <Notice kind="error">Dernier rafraîchissement en échec : {error}</Notice>}
      <div className="grid-stats" data-tour="health">
        <StatCard icon={Clock} label="Disponibilité" value={formatUptime(health.uptime_s)} hint={`démarré le ${formatDateTime(health.started_at)}`} />
        <StatCard
          icon={Radio}
          label="Clients WebSocket"
          value={health.websocket_alert_clients + health.websocket_platform_clients}
          hint={`${health.websocket_alert_clients} sur les alertes · ${health.websocket_platform_clients} sur les missions`}
        />
        <StatCard icon={Bell} label="Alertes, dernière heure" value={health.alerts_last_hour} hint={`${health.alerts_total} depuis le démarrage · ${health.pending} en attente`} />
        <StatCard
          icon={Gauge}
          label="Latence image → écran (mesurée)"
          value={latencyRangeText()}
          hint={`démo du ${LATENCY_REFERENCE.date}, ${LATENCY_REFERENCE.alerts} alertes sur ${LATENCY_REFERENCE.trials} essais · exigence ${LATENCY_REFERENCE.limitMs / 1000} s`}
        />
        <StatCard
          icon={Gauge}
          label="Serveur → écran, en direct"
          value={lat ? ms(lat.median) : '—'}
          hint={lat ? `médiane sur ${count(lat.count, 'affichage', 'affichages')} · max ${ms(lat.max)} · dernière ${ms(lat.last)}` : 'aucune alerte affichée depuis le démarrage'}
        />
      </div>
      <div className="card" data-testid="worker-status">
        <h2>
          <TriangleAlert size={18} aria-hidden="true" /> Caméras en mode dégradé (worker)
        </h2>
        <p className="muted">
          {workerStatusSummary(worker)}
          {worker?.updated_at && ` Fichier mis à jour le ${formatDateTime(worker.updated_at)}.`}
        </p>
        {worker?.cameras?.length > 0 && (
          <div className="table-wrap">
          <table className="cards-on-mobile">
            <thead>
              <tr>
                <th scope="col">Caméra</th>
                <th scope="col">Motif</th>
                <th scope="col">Depuis</th>
              </tr>
            </thead>
            <tbody>
              {worker.cameras.map((c) => (
                <tr key={c.camera_id}>
                  <td data-label="Caméra">{c.camera_id}</td>
                  <td data-label="Motif">{reasonText(c)}</td>
                  <td data-label="Depuis">{c.since ? formatDateTime(c.since) : 'inconnu'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
      </div>
      <div className="card">
        <h2>
          <Activity size={18} aria-hidden="true" /> Alertes reçues par heure (24 dernières heures, UTC)
        </h2>
        <div className="hour-bars" role="img" aria-label="Alertes reçues par heure sur 24 heures">
          {health.alerts_per_hour.map((h) => (
            <div
              key={h.hour}
              className="hour-bar"
              title={`${utcHourLabel(h.hour)} : ${count(h.count, 'alerte', 'alertes')}`}
            >
              <span style={{ height: `${(h.count / peak) * 100}%` }} className={h.count ? '' : 'zero'} />
              <small>{new Date(h.hour).getUTCHours()}</small>
            </div>
          ))}
        </div>
        <div className="sr-only">
          <table>
          <caption>Alertes par heure</caption>
          <tbody>
            {health.alerts_per_hour.map((h) => (
              <tr key={h.hour}>
                <th>{formatDateTime(h.hour)}</th>
                <td>{h.count}</td>
              </tr>
            ))}
          </tbody>
          </table>
        </div>
      </div>
      <p className="muted small">
        Latence mesurée = affichage de l'alerte dans le navigateur − fin du traitement de l'image qui
        la déclenche (démo du {LATENCY_REFERENCE.date}, même machine, même horloge) ; c'est le chiffre
        de l'accueil et des slides. La valeur en direct n'en couvre que la fin : heure où le tableau
        de bord a peint la nouvelle alerte − heure de réception par le serveur.
        Le mode mémoire repart de zéro à chaque démarrage.
      </p>
    </>
  );
}
