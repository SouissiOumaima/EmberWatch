// Page of the e-mailed link « /reinitialiser?jeton=… »: choose a new password (one-time link).
import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Check, Circle, KeyRound } from 'lucide-react';
import { confirmPasswordReset } from '../api/client.js';
import { AuthLayout, PasswordField, SubmitButton } from '../components/AuthLayout.jsx';
import { useToast } from '../components/Toasts.jsx';
import { Notice } from '../components/ui.jsx';
import { passwordChecks } from '../utils/accounts.js';

export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get('jeton') ?? '';
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const toast = useToast();
  const checks = passwordChecks(password);

  const submit = async (e) => {
    e.preventDefault();
    if (!checks.every((c) => c.ok) || password !== again) {
      setError(password !== again ? 'Les deux saisies diffèrent.' : 'Le mot de passe ne respecte pas les règles.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await confirmPasswordReset(token, password);
      toast({ tone: 'success', title: 'Mot de passe changé', description: 'Connectez-vous avec le nouveau.' });
      navigate('/connexion');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <h1>Nouveau mot de passe</h1>
      {!token ? (
        <Notice kind="error">Lien incomplet : ouvrez le lien reçu par e-mail, ou demandez-en un nouveau.</Notice>
      ) : (
        <>
          <p>Ce lien ne sert qu'une fois et expire 30 minutes après son envoi.</p>
          {error && <Notice kind="error">{error}</Notice>}
          <form onSubmit={submit} noValidate>
            <PasswordField
              id="reset-password"
              label="Nouveau mot de passe"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby="reset-rules"
              autoFocus
            />
            <ul className="rules" id="reset-rules" aria-label="Règles du mot de passe">
              {checks.map((c) => (
                <li key={c.id} className={c.ok ? 'ok' : undefined}>
                  {c.ok ? <Check size={14} aria-hidden="true" /> : <Circle size={12} aria-hidden="true" />}
                  {c.label}
                  <span className="sr-only">{c.ok ? ' : respecté' : ' : pas encore'}</span>
                </li>
              ))}
            </ul>
            <PasswordField
              id="reset-again"
              label="Confirmer le mot de passe"
              autoComplete="new-password"
              value={again}
              onChange={(e) => setAgain(e.target.value)}
              error={again && again !== password ? 'Les deux saisies diffèrent.' : null}
            />
            <SubmitButton busy={busy} busyLabel="Enregistrement…">
              <KeyRound size={18} aria-hidden="true" /> Changer le mot de passe
            </SubmitButton>
          </form>
        </>
      )}
      <p className="auth-switch">
        <Link to="/mot-de-passe-oublie">
          <ArrowLeft size={14} aria-hidden="true" style={{ verticalAlign: '-2px' }} /> Demander un nouveau lien
        </Link>
      </p>
    </AuthLayout>
  );
}
