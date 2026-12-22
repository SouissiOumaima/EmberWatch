import { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Check, CheckCircle2, Clock, Printer, X, XCircle } from 'lucide-react';
import { Polygon, Polyline, CircleMarker, Tooltip } from 'react-leaflet';
import { USE_MOCKS, getAlertHistory, getEvidenceBox, getTriangulation } from '../api/client.js';
import MissionPanel from '../components/MissionPanel.jsx';
import EvidenceViewer from '../components/Evidence.jsx';
import { useToast } from '../components/Toasts.jsx';
import LiveMap from '../components/LiveMap.jsx';
import { EmptyState, Loading, Notice, StatusBadge } from '../components/ui.jsx';
import { DISMISS_REASONS, dismissalPayload, reasonLabel } from '../constants/dismissReasons.js';
import { useLive } from '../state/live.jsx';
import { describeLocation, detectorOf, formatLatLon } from '../utils/alertDisplay.js';
import { calibrationNote } from '../utils/referenceFires.js';
import { imageDateFromFrame } from '../utils/missions.js';
import { alertSummary, formatDateTime, formatPercent } from '../utils/platform.js';

const km = (m) => `${(m / 1000).toFixed(1).replace('.', ',')} km`;

function useTriangulation(alertId, count) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (USE_MOCKS || !alertId) return;
    getTriangulation(alertId)
      .then(setResult)
      .catch(() => setResult(null));
  }, [alertId, count]);
  return result;
}

function TriangulationCard({ t, kept }) {
  if (!t) return null;
  return (
    <div className="card" data-tour="triangulation">
      <h2>Triangulation</h2>
      {t.method === 'triangulation' ? (
        <>
          <p className="small">
            Lignes de visée de <strong>deux caméras</strong> croisées : cette alerte et celle de{' '}
            <strong>{t.with_camera}</strong> ({t.gap_min.toFixed(1).replace('.', ',')} min d'écart).
          </p>
          <dl className="kv">
            <dt>Position</dt>
            <dd>
              {formatLatLon(t.lat, t.lon)}
            </dd>
            <dt>Ellipse à 95 %</dt>
            <dd>
              {km(t.semi_major_m)} × {km(t.semi_minor_m)} (demi-axes)
            </dd>
            <dt>Angle entre visées</dt>
            <dd>{t.angle_between_deg.toFixed(1).replace('.', ',')}°</dd>
            <dt>Distances</dt>
            <dd>{t.ranges_m.map(km).join(' et ')}</dd>
          </dl>
          <p className="muted small">
            Azimut = cap de la caméra + position de la boîte dans l'image (champ horizontal I5).
            L'ellipse à 95 % ne couvre que la largeur de la boîte, pas l'erreur de cap : le cap I5
            lui-même n'est pas vérifié.
          </p>
        </>
      ) : (
        <p className="small">
          Pas de triangulation : {t.reason}.{' '}
          {kept ? `La position de l'alerte est conservée (${kept}).` : "L'alerte n'a pas encore de position."}
          {t.azimuth_deg != null && (
            <span className="muted"> Azimut de la boîte : {t.azimuth_deg.toFixed(1).replace('.', ',')}°.</span>
          )}
        </p>
      )}
    </div>
  );
}

function TriangulationLayer({ t, cameras }) {
  if (t?.method !== 'triangulation') return null;
  const color = '#1d4f91';
  return (
    <>
      {cameras.map((c) => (
        <Polyline key={c.camera_id} positions={[[c.lat, c.lon], [t.lat, t.lon]]} pathOptions={{ color, weight: 1.5, dashArray: '3 5' }} />
      ))}
      <Polygon positions={t.polygon} pathOptions={{ color, weight: 2, fillOpacity: 0.12 }}>
        <Tooltip sticky>Ellipse à 95 % : largeur de la boîte seulement, pas l'erreur de cap</Tooltip>
      </Polygon>
      <CircleMarker center={[t.lat, t.lon]} radius={6} pathOptions={{ color: '#fff', weight: 2, fillColor: color, fillOpacity: 1 }}>
        <Tooltip>Position triangulée</Tooltip>
      </CircleMarker>
    </>
  );
}

export function HistoryList({ events }) {
  if (!events) return <Loading label="Chargement de l'historique…" />;
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={`${e.kind}-${i}`}>
          {e.kind === 'received' ? (
            <Clock size={18} aria-hidden="true" />
          ) : e.decision === 'CONFIRM' ? (
            <CheckCircle2 size={18} color="#c77700" aria-hidden="true" />
          ) : (
            <XCircle size={18} aria-hidden="true" />
          )}
          <div>
            <strong>
              {e.kind === 'received'
                ? 'Alerte reçue par la plateforme'
                : e.decision === 'CONFIRM'
                  ? 'Alerte confirmée'
                  : `Alerte rejetée : ${reasonLabel(e.reason_code)}`}
            </strong>
            <div className="muted small">
              {e.at ? formatDateTime(e.at) : 'heure non enregistrée'}
              {e.kind === 'decision' && ` · par ${e.operator ?? 'opérateur inconnu'}`}
            </div>
            {e.reason && <div className="small">Note : {e.reason}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}

// Shown when the address names no alert of this server.
export const GONE =
  "Cette alerte n'est pas sur ce serveur : les alertes sont gardées en mémoire et perdues au redémarrage de l'API, ou le lien est erroné.";

// `alertId`: null while the alert is unknown, so that no request is sent for nothing.
export function useAlertExtras(alertId, status) {
  const [history, setHistory] = useState(null);
  const [box, setBox] = useState(null);
  useEffect(() => {
    if (!alertId) return;
    getAlertHistory(alertId).then(setHistory).catch(() => setHistory([]));
  }, [alertId, status]);
  useEffect(() => {
    if (!alertId) return;
    getEvidenceBox(alertId).then(setBox).catch(() => setBox(null));
  }, [alertId]);
  return { history, box };
}

export default function AlertDetail() {
  const { alertId } = useParams();
  const [params] = useSearchParams();
  const { alerts, cameras, loading, decide } = useLive();
  const alert = alerts.find((a) => a.alert_id === alertId);
  const camera = cameras.find((c) => c.camera_id === alert?.camera_id);
  const { history, box } = useAlertExtras(alert ? alertId : null, alert?.status);
  const triangulation = useTriangulation(alert ? alertId : null, alerts.length);
  const partner = cameras.find((c) => c.camera_id === triangulation?.with_camera);
  const [index, setIndex] = useState(0);
  const [dismissing, setDismissing] = useState(params.get('rejeter') === '1');
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const toast = useToast();
  const pending = alert?.status === 'PENDING_CONFIRMATION';
  const frames = alert?.evidence_frames ?? [];

  useEffect(() => setIndex(Math.max(frames.length - 1, 0)), [frames.length]);

  const submit = useCallback(
    async (decision) => {
      setBusy(true);
      setError(null);
      try {
        const details = decision === 'DISMISS' ? dismissalPayload(reason, note) : note.trim() ? { reason: note.trim() } : {};
        await decide(alertId, decision, details);
        setDismissing(false);
        toast({
          tone: 'success',
          title: decision === 'CONFIRM' ? 'Alerte confirmée' : 'Alerte rejetée',
          description:
            decision === 'CONFIRM'
              ? `Caméra ${alert?.camera_id} : la décision est enregistrée.`
              : `Motif : ${reasonLabel(details.reason_code)}.`,
        });
      } catch (e) {
        setError(e.message);
      } finally {
        setBusy(false);
      }
    },
    [alertId, decide, note, reason, toast, alert?.camera_id],
  );

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest('input, textarea, select, [role="dialog"]') || e.ctrlKey || e.metaKey) return;
      if (e.key === 'ArrowRight') setIndex((i) => Math.min(i + 1, frames.length - 1));
      else if (e.key === 'ArrowLeft') setIndex((i) => Math.max(i - 1, 0));
      else if ((e.key === 'c' || e.key === 'C') && pending && !busy) submit('CONFIRM');
      else if ((e.key === 'r' || e.key === 'R') && pending) setDismissing(true);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [frames.length, pending, busy, submit]);

  if (loading) return <Loading />;
  if (!alert) {
    return (
      <EmptyState title="Alerte introuvable" heading>
        {GONE} <Link to="/plateforme/alertes">Retour aux alertes</Link>
      </EmptyState>
    );
  }
  const loc = describeLocation(alert.location);
  const calibration = calibrationNote(alert);
  const detector = detectorOf(alert.models);

  return (
    <>
      <div className="page-header">
        <div>
          <Link to="/plateforme" className="small">
            <ArrowLeft size={14} aria-hidden="true" /> Tableau de bord
          </Link>
          <h1>
            Alerte · {alert.camera_id} <StatusBadge status={alert.status} />
          </h1>
        </div>
        <Link to={`/plateforme/alertes/${alert.alert_id}/rapport`} className="btn">
          <Printer size={16} aria-hidden="true" /> Rapport imprimable
        </Link>
      </div>
      <p className="summary">{alertSummary(alert)}</p>
      {error && <Notice kind="error">{error}</Notice>}
      <div className="detail-grid">
        <div className="card">
          <h2>Images de preuve</h2>
          <EvidenceViewer frames={frames} box={box} index={Math.min(index, Math.max(frames.length - 1, 0))} onIndex={setIndex} />
        </div>
        <div style={{ display: 'grid', gap: '1rem', alignContent: 'start' }}>
          <div className="card">
            <h2>Décision</h2>
            {pending ? (
              <>
                <div className="field">
                  <label htmlFor="note">Note de l'opérateur (facultative)</label>
                  <textarea
                    id="note"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Ce que vous voyez, l'action engagée…"
                  />
                </div>
                {dismissing ? (
                  <div className="field">
                    <label htmlFor="reason">Motif du rejet (obligatoire)</label>
                    <select id="reason" value={reason} onChange={(e) => setReason(e.target.value)}>
                      <option value="">Choisir un motif…</option>
                      {DISMISS_REASONS.map((r) => (
                        <option key={r.code} value={r.code}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                    <div className="actions" style={{ marginTop: '0.5rem' }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={!reason || busy}
                        onClick={() => submit('DISMISS')}
                      >
                        <X size={16} aria-hidden="true" /> Rejeter l'alerte
                      </button>
                      <button type="button" className="btn" onClick={() => setDismissing(false)}>
                        Annuler
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="actions">
                    <button type="button" className="btn btn-success" disabled={busy} onClick={() => submit('CONFIRM')}>
                      <Check size={16} aria-hidden="true" /> Confirmer <kbd>C</kbd>
                    </button>
                    <button type="button" className="btn" onClick={() => setDismissing(true)}>
                      <X size={16} aria-hidden="true" /> Rejeter… <kbd>R</kbd>
                    </button>
                  </div>
                )}
              </>
            ) : (
              <p>
                Décision prise : <StatusBadge status={alert.status} />
              </p>
            )}
          </div>
          <div className="card">
            <h2>Détection</h2>
            <dl className="kv">
              <dt>Caméra</dt>
              <dd>{alert.camera_id}</dd>
              <dt>Détection</dt>
              <dd>{formatDateTime(alert.t_first_detection)}</dd>
              <dt>Image d'origine</dt>
              <dd>
                {formatDateTime(imageDateFromFrame(frames[frames.length - 1])?.toISOString() ?? alert.t_first_detection)}
                <div className="muted small">horodatage du fichier FIgLib (date réelle de la prise de vue)</div>
              </dd>
              <dt>Confiance</dt>
              <dd>{formatPercent(alert.confidence)}</dd>
              <dt>Position</dt>
              <dd className={`location${loc.coarse ? ' location-coarse' : ''}`}>
                {loc.text} {loc.uncertainty}
                <div className="muted small">{loc.method}</div>
              </dd>
              {calibration && (
                <>
                  <dt>Calibration</dt>
                  <dd data-testid="calibration-note">
                    {calibration}
                    <div className="muted small">chapitre M5, test de Whittier (docs/rapport/m5_geolocalisation.md)</div>
                  </dd>
                </>
              )}
              {alert.bearing_deg != null && (
                <>
                  <dt>Azimut</dt>
                  <dd>
                    {alert.bearing_deg.toFixed(1).replace('.', ',')}°
                    {alert.elevation_deg != null && ` · élévation ${alert.elevation_deg.toFixed(1).replace('.', ',')}°`}
                  </dd>
                </>
              )}
              <dt>Séquence</dt>
              <dd className="small">{alert.sequence_id ?? '—'}</dd>
              <dt>Détecteur</dt>
              <dd data-testid="detector">{detector.label}</dd>
              <dt>Modèles</dt>
              <dd className="small">
                {Object.entries(alert.models ?? {})
                  .map(([k, v]) => `${k} : ${v}`)
                  .join(' · ')}
              </dd>
            </dl>
            {loc.coarse && (
              <p className="muted small" style={{ marginTop: '0.6rem' }}>
                Position grossière, à ne pas prendre pour celle du feu : vérifier l'azimut et le champ de
                vision de la caméra (cap I5, calibration).
              </p>
            )}
          </div>
          <TriangulationCard t={triangulation} kept={loc.uncertainty} />
          <MissionPanel alert={alert} />
          <div className="card">
            <h2>Historique</h2>
            <HistoryList events={history} />
          </div>
        </div>
      </div>
      <div className="card map-card" style={{ minHeight: 360 }}>
        <LiveMap
          alerts={[alert]}
          cameras={[camera, partner].filter(Boolean)}
          showLegend={false}
          points={
            triangulation?.method === 'triangulation'
              ? [...triangulation.polygon, ...[camera, partner].filter(Boolean).map((c) => [c.lat, c.lon])]
              : null
          }
        >
          <TriangulationLayer t={triangulation} cameras={[camera, partner].filter(Boolean)} />
        </LiveMap>
      </div>
    </>
  );
}
