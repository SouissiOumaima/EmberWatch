import { describe, expect, it } from 'vitest';
import { reasonText, workerStatusSummary } from './workerStatus.js';

describe('worker status', () => {
  it('says when the file is not configured, missing or unreadable', () => {
    expect(workerStatusSummary(undefined)).toContain('non configuré');
    expect(workerStatusSummary({ configured: true, present: false, file: 's.json', cameras: [] })).toContain('absent');
    expect(workerStatusSummary({ configured: true, present: true, error: 'unreadable', file: 's.json', cameras: [] })).toContain(
      'illisible',
    );
  });

  it('counts the degraded cameras', () => {
    expect(workerStatusSummary({ configured: true, present: true, cameras: [] })).toBe('Aucune caméra en mode dégradé.');
    const two = { configured: true, present: true, cameras: [{ camera_id: 'a' }, { camera_id: 'b' }] };
    expect(workerStatusSummary(two)).toBe('2 caméras en mode dégradé.');
  });

  it('translates known reasons and keeps the worker message otherwise', () => {
    expect(reasonText({ reason: 'dark' })).toContain('trop sombre');
    expect(reasonText({ reason: 'new', message: 'worker text' })).toBe('worker text');
    expect(reasonText({})).toBe('motif inconnu');
  });
});
