import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Bell, Camera, CheckCircle2, CloudSun, ExternalLink, XCircle } from 'lucide-react';
import LiveMap from '../components/LiveMap.jsx';
import { useToast } from '../components/Toasts.jsx';
import { EmptyState, Loading, Notice, PageHeader, StatCard, StatusBadge } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { describeLocation } from '../utils/alertDisplay.js';
import { formatDateTime, formatPercent, sortByUrgency } from '../utils/platform.js';
import { calibrationLabel, forecastLabel } from '../utils/scenario.js';

const CARD_CLASS = {
  PENDING_CONFIRMATION: 'pending',
  CONFIRMED: 'confirmed',
  DISMISSED: 'dismissed',
};

// The card is not itself a control (a link inside a button is invalid and was announced
// badly): the camera name is the button that selects the alert, a click anywhere on the card
// does the same with the mouse, and « Voir le détail » stays a separate link.
export function AlertCard({ alert, selected, isNew, onSelect }) {
  const loc = describeLocation(alert.location);
  return (
    <div
      className={`alert-card ${CARD_CLASS[alert.status] ?? ''}${selected ? ' selected' : ''}`}
      onClick={() => onSelect(alert.alert_id)}
    >
      <div className="alert-card-head">
        <button
          type="button"
          className="alert-card-select"
          aria-pressed={selected}
          aria-label={`Sélectionner l'alerte de ${alert.camera_id}`}
          onClick={(e) => {
            e.stopPropagation();
            onSelect(alert.alert_id);
          }}
        >
          {alert.camera_id}
        </button>
        <StatusBadge status={alert.status} />
      </div>
      <div className="alert-card-meta">
        Confiance {formatPercent(alert.confidence)} · {formatDateTime(alert.t_first_detection)}
      </div>
      <div className="alert-card-meta">
        {loc.coarse ? 'Position approximative' : 'Position'} {loc.uncertainty ?? ''}
        {isNew && (
          <span className="badge badge-pending" style={{ marginLeft: 6 }}>
            Nouvelle
          </span>
        )}
      </div>
      <Link
        to={`/plateforme/alertes/${alert.alert_id}`}
        className="small alert-card-link"
        onClick={(e) => e.stopPropagation()}
      >
        Voir le détail <ExternalLink size={12} aria-hidden="true" />
      </Link>
    </div>
  );
}

export default function Dashboard() {
  const { alerts, cameras, forecasts, grids, loading, newIds, decide } = useLive();
  const [selectedId, setSelectedId] = useState(null);
  const [message, setMessage] = useState(null);
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const queue = useMemo(() => sortByUrgency(alerts), [alerts]);
  const counts = useMemo(
    () => ({
      pending: alerts.filter((a) => a.status === 'PENDING_CONFIRMATION').length,
      confirmed: alerts.filter((a) => a.status === 'CONFIRMED').length,
      dismissed: alerts.filter((a) => a.status === 'DISMISSED').length,
    }),
    [alerts],
  );
  const selected = queue.find((a) => a.alert_id === selectedId) ?? null;

  // keyboard shortcuts of the queue (help: "?")
  useEffect(() => {
    const onKey = async (e) => {
      if (e.target.closest('input, textarea, select, [role="dialog"]') || e.ctrlKey || e.metaKey) return;
      const index = queue.findIndex((a) => a.alert_id === selectedId);
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const next = e.key === 'ArrowDown' ? Math.min(index + 1, queue.length - 1) : Math.max(index - 1, 0);
        if (queue[next]) setSelectedId(queue[next].alert_id);
      } else if (e.key === 'Enter' && selected) {
        navigate(`/plateforme/alertes/${selected.alert_id}`);
      } else if ((e.key === 'c' || e.key === 'C') && selected?.status === 'PENDING_CONFIRMATION') {
        try {
          await decide(selected.alert_id, 'CONFIRM');
          setMessage(`Alerte de ${selected.camera_id} confirmée.`);
          toast({ tone: 'success', title: 'Alerte confirmée', description: `Caméra ${selected.camera_id}.` });
        } catch (err) {
          setMessage(err.message);
        }
      } else if ((e.key === 'r' || e.key === 'R') && selected?.status === 'PENDING_CONFIRMATION') {
        // a dismissal needs an M4 reason: open the detail page on the dismissal form
        navigate(`/plateforme/alertes/${selected.alert_id}?rejeter=1`);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [queue, selectedId, selected, decide, navigate, toast]);

  // keep a valid selection: the most urgent alert by default
  useEffect(() => {
    if (!selected && queue.length) setSelectedId(queue[0].alert_id);
  }, [queue, selected]);

  if (loading) return <Loading variant="cards" label="Chargement des alertes et des caméras…" />;

  return (
    <>
      <PageHeader
        title="Tableau de bord"
        subtitle="Les alertes arrivent en direct ; chacune attend la décision d'un opérateur."
      />
      <div className="grid-stats">
        <StatCard icon={Bell} label="En attente" value={counts.pending} tone="red" />
        <StatCard icon={CheckCircle2} label="Confirmées" value={counts.confirmed} />
        <StatCard icon={XCircle} label="Rejetées" value={counts.dismissed} />
        <StatCard
          icon={Camera}
          label="Caméras du réseau"
          value={cameras.length}
          hint="Liste des caméras du projet ; leur état en ligne n'est pas encore remonté"
        />
      </div>
      {location.state?.denied && (
        <Notice kind="error">Cette page est réservée aux administrateurs : retour au tableau de bord.</Notice>
      )}
      {message && <Notice>{message}</Notice>}
      <div className="dashboard-grid">
        <div className="card map-card" data-tour="map">
          <LiveMap
            alerts={alerts}
            cameras={cameras}
            forecasts={forecasts}
            grids={grids}
            newIds={newIds}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        </div>
        <div className="card" data-tour="queue">
          <h2>
            File d'alertes <span className="muted small">(par urgence)</span>
          </h2>
          <p className="muted small">
            <kbd>↑</kbd> <kbd>↓</kbd> naviguer · <kbd>C</kbd> confirmer · <kbd>R</kbd> rejeter ·{' '}
            <kbd>?</kbd> aide
          </p>
          {queue.length === 0 ? (
            <EmptyState icon={CloudSun} title="Aucune alerte pour le moment">
              Les nouvelles alertes apparaîtront ici et sur la carte, sans recharger la page.
            </EmptyState>
          ) : (
            <div className="queue">
              {queue.map((a) => (
                <AlertCard
                  key={a.alert_id}
                  alert={a}
                  selected={a.alert_id === selectedId}
                  isNew={Boolean(newIds[a.alert_id])}
                  onSelect={setSelectedId}
                />
              ))}
            </div>
          )}
          {forecasts.length > 0 && (
            <div style={{ marginTop: '1rem' }}>
              <h3>Prévisions de propagation</h3>
              {forecasts.map((f) => (
                <p key={f.forecast_id} className="small">
                  <strong>{forecastLabel(f)}</strong>
                  {forecastLabel(f) !== f.fire_event_id && <span className="muted"> ({f.fire_event_id})</span>} · pour
                  le {f.issued_for} · {f.model}
                  {calibrationLabel(f) && <> · {calibrationLabel(f)}</>}
                  <br />
                  <span className="muted">
                    {grids[f.forecast_id]
                      ? 'Couche affichée sur la carte'
                      : 'Couche indisponible (raster absent)'}
                  </span>
                </p>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
