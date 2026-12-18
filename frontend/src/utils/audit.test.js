import { describe, expect, it } from 'vitest';
import { auditToCsv, filterAudit } from './audit.js';

const log = [
  { at: '2026-12-18T09:00:00Z', actor: 'admin', category: 'connexion', action: 'connexion', target: null, detail: null },
  { at: '2026-12-18T10:00:00Z', actor: 'operateur', category: 'décision', action: 'alerte rejetée', target: 'abc', detail: 'haze; brume' },
  { at: '2026-12-18T11:00:00Z', actor: 'Équipe 2', category: 'mission', action: 'mission : en route', target: 'abc', detail: null },
];

describe('audit', () => {
  it('filters by category, text and period', () => {
    expect(filterAudit(log, { category: 'décision' })).toHaveLength(1);
    expect(filterAudit(log, { query: 'ABC' }).map((e) => e.actor)).toEqual(['operateur', 'Équipe 2']);
    expect(filterAudit(log, { from: '2026-12-18T09:30:00Z', to: '2026-12-18T10:30:00Z' })).toHaveLength(1);
    expect(filterAudit(log)).toHaveLength(3);
  });
  it('exports a CSV that a spreadsheet reads', () => {
    const csv = auditToCsv(log).split('\n');
    expect(csv[0]).toBe('quand_utc;qui;categorie;quoi;cible;detail');
    expect(csv[1]).toBe('2026-12-18T09:00:00Z;admin;connexion;connexion;;');
    expect(csv[2]).toBe('2026-12-18T10:00:00Z;operateur;décision;alerte rejetée;abc;"haze; brume"');
  });
});
