// Audit log: filters and CSV export (semicolon separator, for a spreadsheet in French settings).
import { csvCell } from './platform.js';

export const AUDIT_CATEGORIES = ['connexion', 'décision', 'compte', 'caméra', 'mission'];

export function filterAudit(entries, { category = '', query = '', from = '', to = '' } = {}) {
  const q = query.trim().toLowerCase();
  const start = from ? new Date(from).getTime() : -Infinity;
  const end = to ? new Date(to).getTime() : Infinity;
  return entries.filter((e) => {
    const at = new Date(e.at).getTime();
    if (category && e.category !== category) return false;
    if (at < start || at > end) return false;
    if (!q) return true;
    return [e.actor, e.action, e.target, e.detail].some((v) => v && v.toLowerCase().includes(q));
  });
}

export function auditToCsv(entries) {
  const header = ['quand_utc', 'qui', 'categorie', 'quoi', 'cible', 'detail'];
  const rows = entries.map((e) => [e.at, e.actor, e.category, e.action, e.target, e.detail]);
  return [header, ...rows].map((r) => r.map(csvCell).join(';')).join('\n');
}
