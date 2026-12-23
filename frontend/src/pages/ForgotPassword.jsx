import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Mail } from 'lucide-react';
import { requestPasswordReset } from '../api/client.js';
import { AuthLayout, FloatField, SubmitButton } from '../components/AuthLayout.jsx';
import { Notice } from '../components/ui.jsx';
import { isValidEmail } from '../utils/accounts.js';

// Sends a one-time link (30 minutes) when the server has SMTP configured; without it, the
// page says so plainly instead of pretending that a link was sent.
export default function ForgotPassword() {
  const [email, setEmail] = useState('');
  const [fieldError, setFieldError] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (!isValidEmail(email)) {
      setFieldError('Adresse e-mail invalide.');
      return;
    }
    setFieldError(null);
    setBusy(true);
    try {
      await requestPasswordReset(email.trim());
      setAnswer({ kind: 'success', text: 'Si un compte existe pour cette adresse, un lien vient de lui être envoyé. Il est valable 30 minutes et ne sert qu’une fois.' });
    } catch (err) {
      setAnswer({ kind: err.status === 503 ? 'warning' : 'error', text: err.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <h1>Mot de passe oublié</h1>
      <p>Indiquez l'adresse e-mail de votre compte.</p>
      {answer && <Notice kind={answer.kind}>{answer.text}</Notice>}
      <form onSubmit={submit} noValidate>
        <FloatField
          id="reset-email"
          type="email"
          label="Adresse e-mail"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={fieldError}
          autoFocus
        />
        <SubmitButton busy={busy} busyLabel="Envoi…">
          <Mail size={18} aria-hidden="true" /> Recevoir un lien
        </SubmitButton>
      </form>
      <p className="auth-switch">
        <Link to="/connexion">
          <ArrowLeft size={14} aria-hidden="true" style={{ verticalAlign: '-2px' }} /> Retour à la
          connexion
        </Link>
      </p>
    </AuthLayout>
  );
}
