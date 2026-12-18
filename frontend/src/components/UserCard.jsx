// Admin view of one account: details, last login, number of decisions, and a reset link.
import { useEffect, useState } from 'react';
import { Copy, KeyRound } from 'lucide-react';
import { createResetLink, getUserCard } from '../api/client.js';
import { ACCOUNT_STATUS, ROLE_LABELS } from '../utils/accounts.js';
import { formatDateTime } from '../utils/platform.js';
import Avatar from './Avatar.jsx';
import { useToast } from './Toasts.jsx';
import { Loading, Modal, Notice } from './ui.jsx';

export default function UserCard({ account, onClose }) {
  const [card, setCard] = useState(null);
  const [error, setError] = useState('');
  const [link, setLink] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    getUserCard(account.username)
      .then(setCard)
      .catch((e) => setError(e.message));
  }, [account.username]);

  const reset = async () => {
    setBusy(true);
    try {
      setLink(await createResetLink(account.username));
    } catch (e) {
      toast({ tone: 'error', title: 'Lien non créé', description: e.message });
    } finally {
      setBusy(false);
    }
  };

  const shown = card ?? account;
  return (
    <Modal title={`Fiche de ${account.name}`} onClose={onClose}>
      <div className="user-card-head">
        <Avatar user={shown} size="lg" />
        <div>
          <strong>{shown.name}</strong>
          <div className="muted small">{shown.email ?? shown.username}</div>
          <span className={`badge ${ACCOUNT_STATUS[shown.status]?.badge ?? ''}`}>
            {ACCOUNT_STATUS[shown.status]?.label} · {ROLE_LABELS[shown.role]}
          </span>
        </div>
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      {!card && !error && <Loading rows={3} />}
      {card && (
        <dl className="kv">
          <dt>Identifiant</dt>
          <dd>{card.username}</dd>
          <dt>Téléphone</dt>
          <dd>{card.phone || <span className="muted">non renseigné</span>}</dd>
          <dt>Organisation</dt>
          <dd>{card.organization || <span className="muted">non renseignée</span>}</dd>
          <dt>Dernière connexion</dt>
          <dd>{card.last_login_at ? formatDateTime(card.last_login_at) : <span className="muted">aucune enregistrée</span>}</dd>
          <dt>Décisions</dt>
          <dd>
            {card.decisions} ({card.confirmed} confirmées, {card.dismissed} rejetées)
            {card.last_decision_at && <div className="muted small">dernière le {formatDateTime(card.last_decision_at)}</div>}
          </dd>
          <dt>Compte créé</dt>
          <dd>{card.created_at ? formatDateTime(card.created_at) : <span className="muted">compte de démonstration</span>}</dd>
        </dl>
      )}
      <p className="muted small">
        Décisions comptées sur les alertes gardées par le serveur (le mode mémoire repart de zéro à
        chaque redémarrage).
      </p>
      <h3>Réinitialiser le mot de passe</h3>
      {link ? (
        <>
          <p className="small">
            Lien à usage unique, valable {link.expires_in_min} minutes
            {link.emailed ? ' ; il a aussi été envoyé par e-mail.' : ' ; transmettez-le à la personne.'}
          </p>
          <code className="mission-url">{link.link}</code>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() =>
              navigator.clipboard
                ?.writeText(link.link)
                .then(() => toast({ tone: 'success', title: 'Lien copié' }))
                .catch(() => {})
            }
          >
            <Copy size={15} aria-hidden="true" /> Copier
          </button>
        </>
      ) : (
        <button type="button" className="btn" onClick={reset} disabled={busy || account.status !== 'active'}>
          <KeyRound size={16} aria-hidden="true" /> Créer un lien de réinitialisation
        </button>
      )}
    </Modal>
  );
}
