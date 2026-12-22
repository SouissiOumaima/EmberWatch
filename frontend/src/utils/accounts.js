// Rules of the sign-up form, the same as the backend's (backend/app/alerts/accounts.py).
export const PASSWORD_MIN_LENGTH = 10;
const PASSWORD_MAX_BYTES = 72;
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function passwordChecks(password) {
  return [
    { id: 'length', label: `Au moins ${PASSWORD_MIN_LENGTH} caractères`, ok: password.length >= PASSWORD_MIN_LENGTH },
    { id: 'letter', label: 'Au moins une lettre', ok: /[A-Za-zÀ-ÿ]/.test(password) },
    { id: 'digit', label: 'Au moins un chiffre', ok: /\d/.test(password) },
    {
      id: 'bytes',
      label: `Pas trop long : ${PASSWORD_MAX_BYTES} caractères au plus (une lettre accentuée compte double)`,
      ok: new TextEncoder().encode(password).length <= PASSWORD_MAX_BYTES,
    },
  ];
}

export function isValidEmail(email) {
  return EMAIL_PATTERN.test(email.trim());
}

export const ACCOUNT_STATUS = {
  pending: { label: 'En attente', badge: 'badge-pending' },
  active: { label: 'Actif', badge: 'badge-ok' },
  rejected: { label: 'Refusé', badge: 'badge-dismissed' },
  disabled: { label: 'Désactivé', badge: 'badge-dismissed' },
};

export const ROLE_LABELS = { operator: 'Opérateur', admin: 'Admin' };

// Two letters for the avatar: « Amel Ben Ali » -> « AB », « admin » -> « AD ».
export function initials(name = '') {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return '?';
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}
