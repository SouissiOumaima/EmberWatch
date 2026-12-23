// Shift report (« rapport de garde »): alerts and decisions of a period, operator and delays,
// printed to PDF by the browser (« Enregistrer au format PDF »).
import { useEffect, useMemo, useState } from 'react';
import { Printer } from 'lucide-react';
import { getAlertsTimeline, getDecisions } from '../api/client.js';
import { SaherMark } from '../components/brand/SaherLogo.jsx';
import { Loading, Notice, PageHeader, StatusBadge } from '../components/ui.jsx';
import { reasonLabel } from '../constants/dismissReasons.js';
import { useLive } from '../state/live.jsx';
import { useSession } from '../state/session.jsx';
import { formatDateTime } from '../utils/platform.js';
import { endOfMinute, formatDelay, fromUtcInput, shiftReport, utcInput } from '../utils/shift.js';

export default function ShiftReport() {
  const { alerts, loading } = useLive();
  const { user } = useSession();
  const [decisions, setDecisions] = useState(null);
  const [error, setError] = useState('');
  const now = useMemo(() => new Date(), []);
  const [from, setFrom] = useState(() => utcInput(new Date(now.getTime() - 12 * 3600 * 1000)));
  const [to, setTo] = useState(() => utcInput(now));
  const [receivedById, setReceivedById] = useState(() => new Map());
  const [operator, setOperator] = useState('');

  useEffect(() => {
    getDecisions()
      .then(setDecisions)
      .catch((e) => setError(e.message));
    // reception time of every alert, pending ones included (GET /decisions lists decided ones)
    getAlertsTimeline()
      .then((rows) => setReceivedById(new Map(rows.filter((r) => r.received_at).map((r) => [r.alert_id, r.received_at]))))
      .catch(() => setReceivedById(new Map()));
  }, [alerts.length]);

  const operators = useMemo(
    () => [...new Set((decisions ?? []).map((d) => d.operator).filter(Boolean))].sort(),
    [decisions],
  );
  const start = fromUtcInput(from);
  const end = endOfMinute(to);
  const report = useMemo(
    () =>
      decisions && start && end
        ? shiftReport(alerts, decisions, start, end, operator, receivedById)
        : null,
    [alerts, decisions, start, end, operator, receivedById],
  );

  if (loading || (!decisions && !error)) return <Loading />;

  return (
    <div className="shift-report">
      <div className="no-print">
        <PageHeader title="Rapport de garde" subtitle="Alertes reçues et décisions d'une période, à imprimer ou enregistrer en PDF.">
          <button type="button" className="btn btn-primary" onClick={() => window.print()}>
            <Printer size={16} aria-hidden="true" /> Imprimer / PDF
          </button>
        </PageHeader>
        <div className="card toolbar shift-filters">
          <div className="field">
            <label htmlFor="from">Début (UTC)</label>
            <input id="from" type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="to">Fin (UTC)</label>
            <input id="to" type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="operator">Opérateur</label>
            <select id="operator" value={operator} onChange={(e) => setOperator(e.target.value)}>
              <option value="">Tous</option>
              {operators.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      {decisions && !(start && end) && (
        <Notice kind="info">Indiquez une date et une heure de début et de fin pour afficher le rapport.</Notice>
      )}
      {report && (
        <article className="card report-sheet">
          <header className="report-head">
            <span className="brand">
              <SaherMark size={30} className="brand-svg" />
              <span className="brand-name">Saher</span>
            </span>
            <div>
              <h2>Rapport de garde</h2>
              <p className="muted small">
                Du {formatDateTime(start)} au {formatDateTime(fromUtcInput(to))}
                {operator && ` · opérateur ${operator}`} · édité par {user?.name}
              </p>
            </div>
          </header>
          <dl className="shift-summary">
            {[
              ['Alertes reçues', report.total],
              ['Confirmées', report.confirmed],
              ['Rejetées', report.dismissed],
              ['En attente', report.pending],
              ['Délai médian de décision', formatDelay(report.median_delay_s)],
              ['Délai maximal', formatDelay(report.max_delay_s)],
            ].map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          {report.total === 0 ? (
            <p className="muted">Aucune alerte reçue pendant cette période.</p>
          ) : (
            <div className="table-wrap">
              <table className="cards-on-mobile">
                <thead>
                  <tr>
                    <th>Reçue</th>
                    <th>Caméra</th>
                    <th>Statut</th>
                    <th>Opérateur</th>
                    <th>Délai</th>
                    <th>Motif</th>
                  </tr>
                </thead>
                <tbody>
                  {report.rows.map((r) => (
                    <tr key={r.alert_id}>
                      <td data-label="Reçue">{formatDateTime(new Date(r.received_at).toISOString())}</td>
                      <td data-label="Caméra">{r.camera_id}</td>
                      <td data-label="Statut">
                        <StatusBadge status={r.status} />
                      </td>
                      <td data-label="Opérateur">{r.operator ?? '—'}</td>
                      <td data-label="Délai">{formatDelay(r.delay_s)}</td>
                      <td data-label="Motif">{r.reason_code ? reasonLabel(r.reason_code) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {Object.keys(report.operators).length > 0 && (
            <p className="small">
              Décisions par opérateur :{' '}
              {Object.entries(report.operators)
                .map(([o, n]) => `${o} (${n})`)
                .join(', ')}
              .
            </p>
          )}
          <p className="muted small">
            Délai = décision − réception par la plateforme. Heures du serveur Saher.
            {report.unrecorded > 0 &&
              ` ${report.unrecorded} ${report.unrecorded > 1 ? 'alertes sans heure de réception (créées avant le démarrage de ce serveur) ne sont pas comptées' : 'alerte sans heure de réception (créée avant le démarrage de ce serveur) n’est pas comptée'}.`}
          </p>
        </article>
      )}
    </div>
  );
}
