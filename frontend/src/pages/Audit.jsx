// Admin – audit log: who did what and when (logins, decisions, accounts, cameras, missions).
import { useEffect, useMemo, useState } from 'react';
import { Download, ScrollText } from 'lucide-react';
import { getAudit } from '../api/client.js';
import { useToast } from '../components/Toasts.jsx';
import { EmptyState, Loading, Notice, PageHeader } from '../components/ui.jsx';
import { AUDIT_CATEGORIES, auditToCsv, filterAudit } from '../utils/audit.js';
import { reasonLabel } from '../constants/dismissReasons.js';
import { count, formatDateTime } from '../utils/platform.js';

function download(text, name) {
  const blob = new Blob(['\ufeff', text], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export default function Audit() {
  const [log, setLog] = useState(null);
  const [error, setError] = useState('');
  const [filters, setFilters] = useState({ category: '', query: '', from: '', to: '' });
  const toast = useToast();

  useEffect(() => {
    getAudit()
      .then(setLog)
      .catch((e) => setError(e.message));
  }, []);

  const shown = useMemo(() => (log ? filterAudit(log, filters) : []), [log, filters]);
  const set = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));

  return (
    <>
      <PageHeader title="Journal d'audit" subtitle="Connexions, décisions, comptes, caméras et missions : qui, quand, quoi.">
        <button
          type="button"
          className="btn"
          disabled={!shown.length}
          onClick={() => {
            download(auditToCsv(shown), `saher_audit_${new Date().toISOString().slice(0, 10)}.csv`);
            toast({ tone: 'success', title: 'Export CSV prêt', description: `${count(shown.length, 'ligne', 'lignes')}.` });
          }}
        >
          <Download size={16} aria-hidden="true" /> Exporter en CSV
        </button>
      </PageHeader>
      {error && <Notice kind="error">{error}</Notice>}
      {!log && !error && <Loading />}
      {log && (
        <>
          <div className="card toolbar shift-filters">
            <div className="field">
              <label htmlFor="a-cat">Catégorie</label>
              <select id="a-cat" value={filters.category} onChange={set('category')}>
                <option value="">Toutes</option>
                {AUDIT_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="a-q">Recherche (qui, quoi, cible)</label>
              <input id="a-q" type="search" value={filters.query} onChange={set('query')} />
            </div>
            <div className="field">
              <label htmlFor="a-from">Depuis</label>
              <input id="a-from" type="datetime-local" value={filters.from} onChange={set('from')} />
            </div>
            <div className="field">
              <label htmlFor="a-to">Jusqu'à</label>
              <input id="a-to" type="datetime-local" value={filters.to} onChange={set('to')} />
            </div>
          </div>
          {shown.length === 0 ? (
            <div className="card">
              <EmptyState icon={ScrollText} title="Aucune entrée">
                {log.length ? 'Aucune entrée ne correspond aux filtres.' : 'Le journal est vide pour l’instant.'}
              </EmptyState>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="cards-on-mobile">
                <thead>
                  <tr>
                    <th>Quand</th>
                    <th>Qui</th>
                    <th>Catégorie</th>
                    <th>Quoi</th>
                    <th>Cible</th>
                    <th>Détail</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((e, i) => (
                    <tr key={`${e.at}-${i}`}>
                      <td data-label="Quand">{formatDateTime(e.at)}</td>
                      <td data-label="Qui">{e.actor}</td>
                      <td data-label="Catégorie">
                        <span className="badge badge-info">{e.category}</span>
                      </td>
                      <td data-label="Quoi">{e.action}</td>
                      <td data-label="Cible" className="small cell-wrap">
                        {e.target ?? '—'}
                      </td>
                      <td data-label="Détail" className="small cell-wrap">
                        {e.category === 'décision' ? reasonLabel(e.detail) : (e.detail ?? '—')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted small">
            {count(shown.length, 'entrée affichée', 'entrées affichées')} sur {log.length}. Le journal est gardé dans la base des
            comptes (hors Git) ; les 1 000 dernières entrées sont chargées.
          </p>
        </>
      )}
    </>
  );
}
