// Field missions of the control room, live: status set from the field page by the team.
import { Link } from 'react-router-dom';
import { Truck } from 'lucide-react';
import { MissionProgress } from '../components/MissionPanel.jsx';
import { EmptyState, Notice, PageHeader } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { useMissions } from '../state/missions.jsx';
import { missionAlert, missionLabel } from '../utils/missions.js';
import { formatDateTime } from '../utils/platform.js';

export default function Missions() {
  const { missions, error } = useMissions();
  const { alerts, loading } = useLive();
  const byId = Object.fromEntries(alerts.map((a) => [a.alert_id, a]));
  return (
    <>
      <PageHeader
        title="Missions terrain"
        subtitle="Équipes envoyées sur les alertes confirmées ; le statut arrive en direct depuis leur téléphone."
      />
      {error ? (
        <Notice kind="warning">{error}</Notice>
      ) : missions.length === 0 ? (
        <EmptyState icon={Truck} title="Aucune mission pour l'instant">
          Confirmez une alerte, puis « Envoyer une équipe » dans son détail : un lien et un QR code
          sont créés pour l'équipe terrain.
        </EmptyState>
      ) : (
        <div className="mission-list">
          {missions.map((m) => {
            const shown = missionAlert(m, byId, loading);
            return (
              <article key={m.id} className="card mission-card">
                <header>
                  <strong>{shown.title}</strong>
                  {shown.link && (
                    <Link to={shown.link} className="small">
                      Voir l'alerte
                    </Link>
                  )}
                </header>
                {shown.note && <p className="muted small">{shown.note}</p>}
                <MissionProgress status={m.status} />
                <ol className="mission-history small">
                  {m.history.map((h, i) => (
                    <li key={i}>
                      <span className="muted">{formatDateTime(h.at)}</span> · {missionLabel(h.status)}
                      {h.by && <span className="muted"> · {h.by}</span>}
                    </li>
                  ))}
                </ol>
                <p className="muted small">
                  Créée par {m.created_by} · lien valable jusqu'au {formatDateTime(m.expires_at)}
                </p>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
