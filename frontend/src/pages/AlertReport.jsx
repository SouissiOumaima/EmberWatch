import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Printer } from 'lucide-react';
import { EvidenceFrame, HpwrenCredit } from '../components/Evidence.jsx';
import { EmptyState, Loading, StatusBadge } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { describeLocation } from '../utils/alertDisplay.js';
import { alertSummary, formatDateTime, formatPercent } from '../utils/platform.js';
import { HistoryList, useAlertExtras } from './AlertDetail.jsx';
import { SaherMark } from '../components/brand/SaherLogo.jsx';

// One printable page per alert: evidence, position, decision. "Imprimer" also saves a PDF.
export default function AlertReport() {
  const { alertId } = useParams();
  const { alerts, loading } = useLive();
  const alert = alerts.find((a) => a.alert_id === alertId);
  const { history, box } = useAlertExtras(alertId, alert?.status);

  if (loading) return <Loading />;
  if (!alert) return <EmptyState title="Alerte introuvable" />;
  const loc = describeLocation(alert.location);
  const frames = alert.evidence_frames ?? [];

  return (
    <div className="content report">
      <div className="actions no-print">
        <Link to={`/plateforme/alertes/${alert.alert_id}`} className="btn">
          <ArrowLeft size={16} aria-hidden="true" /> Retour à l'alerte
        </Link>
        <button type="button" className="btn btn-primary" onClick={() => window.print()}>
          <Printer size={16} aria-hidden="true" /> Imprimer / enregistrer en PDF
        </button>
      </div>
      <div className="card">
        <div className="page-header">
          <div className="brand" style={{ padding: 0 }}>
            <SaherMark size={30} className="brand-svg" />
            Saher · rapport d'alerte
          </div>
          <StatusBadge status={alert.status} />
        </div>
        <p className="summary" style={{ marginTop: '0.8rem' }}>
          {alertSummary(alert)}
        </p>
        <h2>Images de preuve (de la plus ancienne à la plus récente)</h2>
        <div className="report-frames">
          {frames.map((f, i) => (
            <figure key={f}>
              <div className="timelapse">
                <EvidenceFrame frame={f} box={box} dashed={i !== frames.length - 1} />
              </div>
              <figcaption className="muted small">
                {f.split('/').pop()}
                <HpwrenCredit frame={f} />
              </figcaption>
            </figure>
          ))}
        </div>
        <h2 style={{ marginTop: '1rem' }}>Détection et position</h2>
        <dl className="kv">
          <dt>Caméra</dt>
          <dd>{alert.camera_id}</dd>
          <dt>Détection</dt>
          <dd>{formatDateTime(alert.t_first_detection)}</dd>
          <dt>Confiance</dt>
          <dd>{formatPercent(alert.confidence)}</dd>
          <dt>Position</dt>
          <dd>
            {loc.text} {loc.uncertainty} · {loc.method}
          </dd>
          <dt>Identifiant</dt>
          <dd className="small">{alert.alert_id}</dd>
        </dl>
        <h2 style={{ marginTop: '1rem' }}>Décision et historique</h2>
        <HistoryList events={history} />
        <p className="muted small" style={{ marginTop: '1rem' }}>
          Rapport établi le {formatDateTime(new Date().toISOString())}. Saher (plateforme du projet EmberWatch)
          est une aide à la décision : la position est une estimation, avec l'incertitude indiquée.
        </p>
      </div>
    </div>
  );
}
