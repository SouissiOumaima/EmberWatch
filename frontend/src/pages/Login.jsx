import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Flame, LogIn } from 'lucide-react';
import { Notice } from '../components/ui.jsx';
import { useSession } from '../state/session.jsx';

export default function Login() {
  const { user, login } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const from = useLocation().state?.from ?? '/plateforme';

  if (user) return <Navigate to={from} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <Link to="/" className="brand" style={{ paddingLeft: 0 }}>
          <span className="brand-mark" aria-hidden="true">
            <Flame size={18} />
          </span>
          EmberWatch
        </Link>
        <h1>Connexion</h1>
        <p className="muted">Plateforme de l'opérateur et de l'administration.</p>
        {error && <Notice kind="error">{error}</Notice>}
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="username">Identifiant</label>
            <input
              id="username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="password">Mot de passe</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={busy} style={{ width: '100%', justifyContent: 'center' }}>
            <LogIn size={18} aria-hidden="true" /> {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <div className="notice" style={{ marginTop: '1rem', marginBottom: 0 }}>
          <strong>Comptes de démonstration</strong> (voir docs/demo.md)
          <table style={{ marginTop: '0.4rem' }}>
            <tbody>
              <tr>
                <td>Opérateur</td>
                <td>
                  <code>operateur</code> / <code>emberwatch-operateur</code>
                </td>
              </tr>
              <tr>
                <td>Admin</td>
                <td>
                  <code>admin</code> / <code>emberwatch-admin</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
