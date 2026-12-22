import { describe, expect, it } from 'vitest';
import { HOME_TITLE, pageTitle } from './pageTitle.js';

describe('pageTitle', () => {
  it('names each page in the browser tab', () => {
    expect(pageTitle('/plateforme')).toBe('Tableau de bord · Saher');
    expect(pageTitle('/plateforme/alertes')).toBe('Alertes · Saher');
    expect(pageTitle('/plateforme/alertes/873850a0')).toBe("Détail de l'alerte · Saher");
    expect(pageTitle('/plateforme/alertes/873850a0/rapport')).toBe("Rapport d'alerte · Saher");
    expect(pageTitle('/terrain/abc')).toBe('Mission terrain · Saher');
    expect(pageTitle('/connexion')).toBe('Connexion · Saher');
  });
  it('keeps the home title elsewhere', () => {
    expect(pageTitle('/')).toBe(HOME_TITLE);
    expect(pageTitle('/inconnue')).toBe(HOME_TITLE);
  });
});
