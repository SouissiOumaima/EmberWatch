// Guided tour shown at the first login: steps per role, and where to put each bubble.
const COMMON_START = [
  { target: 'nav-dashboard', title: 'Tableau de bord', text: 'La carte et la file des alertes, en direct. Le badge compte les alertes en attente.' },
  { target: 'map', title: 'Carte', text: 'Caméras, champs de vision et alertes : rouge en attente, orange confirmée, gris rejetée.' },
  { target: 'queue', title: "File d'alertes", text: "Triée par urgence. Ouvrez une alerte pour voir les images de preuve ; C confirme, R rejette avec un motif." },
  { target: 'nav-missions', title: 'Missions terrain', text: "Après confirmation, envoyez une équipe : lien et QR code vers une page mobile, statut suivi en direct." },
  { target: 'nav-replay', title: 'Rejeu', text: 'Rejouez les alertes enregistrées, avec lecture, pause et vitesse.' },
];
const ADMIN = [
  { target: 'nav-users', title: 'Comptes', text: 'Validez les demandes de compte, changez les rôles, ouvrez la fiche de chaque personne.' },
  { target: 'nav-lab', title: 'Labo du seuil', text: 'Les vraies évaluations FIgLib : fausses alarmes, rappel et précision seuil par seuil.' },
  { target: 'nav-health', title: 'Santé du système', text: 'Latence alerte → écran, clients connectés, alertes par heure. Le journal d’audit est juste en dessous.' },
];
const COMMON_END = [
  { target: 'search', title: 'Recherche rapide', text: 'Ctrl K : aller à une page ou ouvrir une alerte au clavier.' },
  { target: 'profile', title: 'Mon profil', text: 'Votre photo, vos coordonnées et votre mot de passe.' },
  { target: 'help', title: 'Aide', text: 'Les raccourcis clavier, et cette visite à relancer quand vous voulez.' },
];

export function tourSteps(role) {
  return [...COMMON_START, ...(role === 'admin' ? ADMIN : []), ...COMMON_END];
}

const GAP = 12;
const MARGIN = 8;

// Bubble position next to the target rect: right of it if it fits, else below, else above;
// always kept inside the viewport. Without a target, the bubble is centred.
export function placeBubble(rect, bubble, viewport) {
  const clampX = (x) => Math.max(MARGIN, Math.min(x, viewport.width - bubble.width - MARGIN));
  const clampY = (y) => Math.max(MARGIN, Math.min(y, viewport.height - bubble.height - MARGIN));
  if (!rect) {
    return { left: clampX((viewport.width - bubble.width) / 2), top: clampY((viewport.height - bubble.height) / 2), side: 'center' };
  }
  if (rect.right + GAP + bubble.width + MARGIN <= viewport.width) {
    return { left: rect.right + GAP, top: clampY(rect.top + rect.height / 2 - bubble.height / 2), side: 'right' };
  }
  if (rect.bottom + GAP + bubble.height + MARGIN <= viewport.height) {
    return { left: clampX(rect.left + rect.width / 2 - bubble.width / 2), top: rect.bottom + GAP, side: 'bottom' };
  }
  return { left: clampX(rect.left + rect.width / 2 - bubble.width / 2), top: clampY(rect.top - GAP - bubble.height), side: 'top' };
}

export const tourKey = (username) => `saher.tour.${username}`;
