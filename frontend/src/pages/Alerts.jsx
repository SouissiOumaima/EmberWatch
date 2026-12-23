import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, SearchX } from 'lucide-react';
import { useToast } from '../components/Toasts.jsx';
import { EmptyState, Loading, PageHeader, StatusBadge } from '../components/ui.jsx';
import { useLive } from '../state/live.jsx';
import { describeLocation, detectorOf } from '../utils/alertDisplay.js';
import { STATUS_LABELS, alertsToCsv, count, filterAlerts, formatDateTime, formatPercent } from '../utils/platform.js';

const EMPTY = { query: '', status: '', camera: '', from: '', to: '', minConfidence: '' };

function download(text, name) {
  // BOM so that spreadsheet software reads the accents correctly
  const blob = new Blob(['\ufeff', text], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export default function Alerts() {
  const { alerts, loading } = useLive();
  const [f, setF] = useState(EMPTY);
  const toast = useToast();
  const cameras = useMemo(() => [...new Set(alerts.map((a) => a.camera_id))].sort(), [alerts]);
  const rows = useMemo(
    () =>
      filterAlerts(alerts, {
        ...f,
        minConfidence: f.minConfidence === '' ? null : Number(f.minConfidence) / 100,
      }).sort((a, b) => new Date(b.t_first_detection) - new Date(a.t_first_detection)),
    [alerts, f],
  );
  const set = (key) => (e) => setF((old) => ({ ...old, [key]: e.target.value }));

  if (loading) return <Loading />;

  return (
    <>
      <PageHeader title="Alertes" subtitle={`${count(rows.length, 'alerte affichée', 'alertes affichées')} sur ${alerts.length}`}>
        <button
          type="button"
          className="btn"
          disabled={!rows.length}
          onClick={() => {
            download(alertsToCsv(rows), 'emberwatch_alertes.csv');
            toast({ tone: 'success', title: 'Export CSV prêt', description: `${count(rows.length, 'alerte', 'alertes')} dans emberwatch_alertes.csv.` });
          }}
        >
          <Download size={16} aria-hidden="true" /> Exporter en CSV
        </button>
      </PageHeader>
      <div className="card toolbar">
        <div className="field" style={{ flex: '2 1 220px' }}>
          <label htmlFor="q">Recherche</label>
          <input id="q" type="search" placeholder="Caméra, séquence, identifiant…" value={f.query} onChange={set('query')} />
        </div>
        <div className="field">
          <label htmlFor="status">Statut</label>
          <select id="status" value={f.status} onChange={set('status')}>
            <option value="">Tous</option>
            {Object.entries(STATUS_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="camera">Caméra</label>
          <select id="camera" value={f.camera} onChange={set('camera')}>
            <option value="">Toutes</option>
            {cameras.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="from">Du (UTC)</label>
          <input id="from" type="date" value={f.from} onChange={set('from')} />
        </div>
        <div className="field">
          <label htmlFor="to">Au (UTC)</label>
          <input id="to" type="date" value={f.to} onChange={set('to')} />
        </div>
        <div className="field" style={{ maxWidth: 150 }}>
          <label htmlFor="conf">Confiance min. (%)</label>
          <input id="conf" type="number" min="0" max="100" step="5" value={f.minConfidence} onChange={set('minConfidence')} />
        </div>
        <button type="button" className="btn btn-ghost" onClick={() => setF(EMPTY)}>
          Réinitialiser
        </button>
      </div>
      {rows.length === 0 ? (
        <div className="card">
          <EmptyState icon={SearchX} title="Aucune alerte ne correspond aux filtres">
            Modifiez ou réinitialisez les filtres.
          </EmptyState>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="cards-on-mobile">
            <thead>
              <tr>
                <th>Détection (UTC)</th>
                <th>Caméra</th>
                <th>Confiance</th>
                <th>Détecteur</th>
                <th>Position</th>
                <th>Statut</th>
                <th>
                  <span className="sr-only">Détail</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => {
                const loc = describeLocation(a.location);
                return (
                  <tr key={a.alert_id}>
                    <td data-label="Détection">{formatDateTime(a.t_first_detection)}</td>
                    <td data-label="Caméra">{a.camera_id}</td>
                    <td data-label="Confiance">{formatPercent(a.confidence)}</td>
                    <td className="small" data-label="Détecteur" title={detectorOf(a.models).label}>
                      {detectorOf(a.models).short}
                    </td>
                    <td className="small" data-label="Position">
                      {loc.text} {loc.uncertainty}
                    </td>
                    <td data-label="Statut">
                      <StatusBadge status={a.status} />
                    </td>
                    <td data-label="">
                      <Link to={`/plateforme/alertes/${a.alert_id}`}>Ouvrir</Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
