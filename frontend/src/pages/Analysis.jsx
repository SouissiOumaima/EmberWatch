import { useEffect, useMemo, useState } from 'react';
import { BarChart3, CheckCircle2, Hourglass, ListChecks } from 'lucide-react';
import { getDecisions } from '../api/client.js';
import { EmptyState, Loading, Notice, PageHeader, StatCard } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { computeStats, count, formatDuration, formatPercent } from '../utils/platform.js';

function Bars({ rows, tone = 'green', empty }) {
  if (!rows.length) return <EmptyState icon={BarChart3} title={empty} />;
  const max = Math.max(...rows.map((r) => r.value));
  return (
    <table>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <td style={{ width: '40%' }}>{r.label}</td>
            <td>
              <div className={`bar${tone === 'red' ? ' bar-red' : ''}`} aria-hidden="true">
                <span style={{ width: `${(100 * r.value) / max}%` }} />
              </div>
            </td>
            <td style={{ width: 60, textAlign: 'right' }}>
              <strong>{r.value}</strong>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Analysis() {
  const { alerts, loading } = useLive();
  const [decisions, setDecisions] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    getDecisions()
      .then(setDecisions)
      .catch((e) => setError(e.message));
  }, [alerts]);
  const stats = useMemo(() => computeStats(alerts, decisions ?? []), [alerts, decisions]);

  if (loading || (!decisions && !error)) return <Loading variant="cards" label="Calcul des statistiques…" />;

  return (
    <>
      <PageHeader
        title="Analyse"
        subtitle="Calculée à partir des alertes et des décisions enregistrées par ce serveur."
      />
      {error && <Notice kind="error">{error}</Notice>}
      <div className="grid-stats">
        <StatCard icon={ListChecks} label="Alertes reçues" value={stats.total} />
        <StatCard
          icon={CheckCircle2}
          label="Taux de confirmation"
          value={formatPercent(stats.confirmationRate)}
          hint={`${count(stats.byStatus.CONFIRMED, 'confirmée', 'confirmées')} sur ${count(stats.byStatus.CONFIRMED + stats.byStatus.DISMISSED, 'décidée', 'décidées')}`}
        />
        <StatCard
          icon={Hourglass}
          label="Délai moyen de décision"
          value={formatDuration(stats.meanDecisionDelayMs)}
          hint={`Sur ${count(stats.decisionsWithDelay, 'décision datée', 'décisions datées')}`}
        />
        <StatCard icon={BarChart3} label="En attente" value={stats.byStatus.PENDING_CONFIRMATION} tone="red" />
      </div>
      <div className="cols-2">
        <div className="card">
          <h2>Motifs de rejet (taxonomie M4)</h2>
          <Bars
            tone="red"
            empty="Aucun rejet enregistré"
            rows={stats.reasons.map(([code, label, n]) => ({ key: code, label, value: n }))}
          />
        </div>
        <div className="card">
          <h2>Fausses alarmes (rejets) par caméra</h2>
          <Bars
            tone="red"
            empty="Aucun rejet enregistré"
            rows={stats.dismissedPerCamera.map(([camera, n]) => ({ key: camera, label: camera, value: n }))}
          />
        </div>
      </div>
      <div className="card">
        <h2>Alertes par jour de détection (UTC)</h2>
        <Bars
          empty="Aucune alerte"
          rows={stats.perDay.map(([day, n]) => ({ key: day, label: day, value: n }))}
        />
        <p className="muted small" style={{ marginTop: '0.6rem' }}>
          Pour les séquences FIgLib rejouées, le jour de détection est celui de l'enregistrement
          d'origine. Les métriques hors ligne du détecteur (fausses alarmes par caméra-jour sur FIgLib
          test) sont dans la fiche du modèle M4, pas sur cette page.
        </p>
      </div>
    </>
  );
}
