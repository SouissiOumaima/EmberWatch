import { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Check, CheckCircle2, Clock, Printer, X, XCircle } from 'lucide-react';
import { getAlertHistory, getEvidenceBox } from '../api/client.js';
import EvidenceViewer from '../components/Evidence.jsx';
import { useToast } from '../components/Toasts.jsx';
import LiveMap from '../components/LiveMap.jsx';
import { EmptyState, Loading, Notice, StatusBadge } from '../components/ui.jsx';
import { DISMISS_REASONS, dismissalPayload, reasonLabel } from '../constants/dismissReasons.js';
import { useLive } from '../state/live.jsx';
import { describeLocation } from '../utils/alertDisplay.js';
import { alertSummary, formatDateTime, formatPercent } from '../utils/platform.js';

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

export function useAlertExtras(alertId, status) {
  const [history, setHistory] = useState(null);
  const [box, setBox] = useState(null);
  useEffect(() => {
    getAlertHistory(alertId).then(setHistory).catch(() => setHistory([]));
  }, [alertId, status]);
  useEffect(() => {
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
  const { history, box } = useAlertExtras(alertId, alert?.status);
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
      <EmptyState title="Alerte introuvable">
        Elle a peut-être été créée par une autre session de l'API. <Link to="/plateforme/alertes">Retour aux alertes</Link>
      </EmptyState>
    );
  }
  const loc = describeLocation(alert.location);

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
              <dt>Confiance</dt>
              <dd>{formatPercent(alert.confidence)}</dd>
              <dt>Position</dt>
              <dd className={`location${loc.coarse ? ' location-coarse' : ''}`}>
                {loc.text} {loc.uncertainty}
                <div className="muted small">{loc.method}</div>
              </dd>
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
              <dt>Modèles</dt>
              <dd className="small">
                {Object.entries(alert.models ?? {})
                  .map(([k, v]) => `${k} : ${v}`)
                  .join(' · ')}
              </dd>
            </dl>
            {loc.coarse && (
              <p className="muted small" style={{ marginTop: '0.6rem' }}>
                Position grossière : vérifier l'azimut et le champ de vision de la caméra.
              </p>
            )}
          </div>
          <div className="card">
            <h2>Historique</h2>
            <HistoryList events={history} />
          </div>
        </div>
      </div>
      <div className="card map-card" style={{ minHeight: 360 }}>
        <LiveMap alerts={[alert]} cameras={camera ? [camera] : []} showLegend={false} />
      </div>
    </>
  );
}
