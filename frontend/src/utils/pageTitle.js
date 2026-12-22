// Title of the browser tab for each page: screen readers announce it and the jury sees which
// page is open. Most specific paths first.
const TITLES = [
  [/^\/plateforme\/alertes\/[^/]+\/rapport$/, "Rapport d'alerte"],
  [/^\/plateforme\/alertes\/[^/]+$/, "Détail de l'alerte"],
  [/^\/plateforme\/alertes$/, 'Alertes'],
  [/^\/plateforme\/cameras$/, 'Caméras'],
  [/^\/plateforme\/tunisie$/, 'Tunisie'],
  [/^\/plateforme\/missions$/, 'Missions terrain'],
  [/^\/plateforme\/rejeu$/, 'Rejeu'],
  [/^\/plateforme\/rapport-de-garde$/, 'Rapport de garde'],
  [/^\/plateforme\/profil$/, 'Mon profil'],
  [/^\/plateforme\/analyse$/, 'Analyse'],
  [/^\/plateforme\/labo-seuil$/, 'Labo du seuil'],
  [/^\/plateforme\/couverture$/, 'Carte de couverture'],
  [/^\/plateforme\/sante$/, 'Santé du système'],
  [/^\/plateforme\/journal$/, "Journal d'audit"],
  [/^\/plateforme\/utilisateurs$/, 'Utilisateurs'],
  [/^\/plateforme\/?$/, 'Tableau de bord'],
  [/^\/connexion$/, 'Connexion'],
  [/^\/inscription$/, 'Créer un compte'],
  [/^\/mot-de-passe-oublie$/, 'Mot de passe oublié'],
  [/^\/reinitialiser$/, 'Nouveau mot de passe'],
  [/^\/terrain\//, 'Mission terrain'],
];

export const HOME_TITLE = 'Saher — veille sur nos forêts de jour ; la nuit, la détection est suspendue';

export function pageTitle(pathname) {
  const match = TITLES.find(([re]) => re.test(pathname));
  return match ? `${match[1]} · Saher` : HOME_TITLE;
}
