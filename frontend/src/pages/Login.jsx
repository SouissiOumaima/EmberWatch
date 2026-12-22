import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { LogIn } from 'lucide-react';
import { AuthLayout, FloatField, PasswordField, SubmitButton } from '../components/AuthLayout.jsx';
import { Notice } from '../components/ui.jsx';
import { useSession } from '../state/session.jsx';

export default function Login() {
  const { user, login, expired } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const from = location.state?.from ?? '/plateforme';

  if (user) return <Navigate to={from} replace />;

  const submit = async (e) => {
    e.preventDefault();
    const missing = {};
    if (!username.trim()) missing.username = 'Saisissez votre identifiant ou votre e-mail.';
    if (!password) missing.password = 'Saisissez votre mot de passe.';
    setErrors(missing);
    setError(null);
    if (Object.keys(missing).length) return;
    setBusy(true);
    try {
      await login(username.trim(), password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <h1>Connexion</h1>
      <p>Plateforme de l'opérateur et de l'administration.</p>
      {location.state?.registered && (
        <Notice kind="success">
          Demande envoyée. Vous pourrez vous connecter dès qu'un administrateur aura validé votre
          compte.
        </Notice>
      )}
      {expired && !error && (
        <Notice kind="warning">
          Votre session a pris fin (le serveur Saher a peut-être redémarré) : reconnectez-vous pour
          reprendre où vous en étiez.
        </Notice>
      )}
      {location.state?.from && !location.state?.registered && !expired && !error && (
        <Notice>Connectez-vous pour ouvrir cette page.</Notice>
      )}
      {error && <Notice kind="error">{error}</Notice>}
      <form onSubmit={submit} noValidate>
        <FloatField
          id="username"
          label="Identifiant ou e-mail"
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          error={errors.username}
          autoFocus
        />
        <PasswordField
          id="password"
          label="Mot de passe"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={errors.password}
        />
        <div className="auth-row">
          <Link to="/mot-de-passe-oublie">Mot de passe oublié ?</Link>
        </div>
        <SubmitButton busy={busy} busyLabel="Connexion…">
          <LogIn size={18} aria-hidden="true" /> Se connecter
        </SubmitButton>
      </form>
      <p className="auth-switch">
        Pas encore de compte ? <Link to="/inscription">Créer un compte</Link>
      </p>
    </AuthLayout>
  );
}
