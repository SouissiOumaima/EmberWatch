import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Check, Circle, UserPlus } from 'lucide-react';
import { register } from '../api/client.js';
import { AuthLayout, FloatField, PasswordField, SubmitButton } from '../components/AuthLayout.jsx';
import { Notice } from '../components/ui.jsx';
import { isValidEmail, passwordChecks } from '../utils/accounts.js';

const ROLES = [
  { value: 'operator', label: 'Opérateur', text: 'Surveille et décide des alertes' },
  { value: 'admin', label: 'Administrateur', text: 'Gère caméras, comptes, analyse' },
];

export default function Register() {
  const [form, setForm] = useState({ name: '', email: '', password: '', requested_role: 'operator' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const checks = passwordChecks(form.password);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    const found = {};
    if (!form.name.trim()) found.name = 'Indiquez votre nom.';
    if (!isValidEmail(form.email)) found.email = 'Adresse e-mail invalide.';
    if (checks.some((c) => !c.ok)) found.password = 'Le mot de passe ne respecte pas toutes les règles.';
    setErrors(found);
    setError(null);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      await register({ ...form, email: form.email.trim(), name: form.name.trim() });
      navigate('/connexion', { state: { registered: true } });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <AuthLayout>
      <h1>Créer un compte</h1>
      <p>Votre demande sera validée par un administrateur avant la première connexion.</p>
      {error && <Notice kind="error">{error}</Notice>}
      <form onSubmit={submit} noValidate>
        <FloatField id="name" label="Nom complet" autoComplete="name" value={form.name} onChange={set('name')} error={errors.name} autoFocus />
        <FloatField id="email" type="email" label="Adresse e-mail" autoComplete="email" value={form.email} onChange={set('email')} error={errors.email} />
        <PasswordField
          id="new-password"
          label="Mot de passe"
          autoComplete="new-password"
          value={form.password}
          onChange={set('password')}
          error={errors.password}
          aria-describedby="password-rules"
        />
        <ul className="rules" id="password-rules" aria-label="Règles du mot de passe">
          {checks.map((c) => (
            <li key={c.id} className={c.ok ? 'ok' : undefined}>
              {c.ok ? <Check size={14} aria-hidden="true" /> : <Circle size={12} aria-hidden="true" />}
              {c.label}
              <span className="sr-only">{c.ok ? ' : respecté' : ' : pas encore'}</span>
            </li>
          ))}
        </ul>
        <fieldset className="role-choice">
          <legend>Rôle demandé</legend>
          {ROLES.map((r) => (
            <label key={r.value} className="role-option">
              <input
                type="radio"
                name="requested_role"
                value={r.value}
                checked={form.requested_role === r.value}
                onChange={set('requested_role')}
              />
              {r.label}
              <span>{r.text}</span>
            </label>
          ))}
        </fieldset>
        <SubmitButton busy={busy} busyLabel="Envoi de la demande…">
          <UserPlus size={18} aria-hidden="true" /> Demander un compte
        </SubmitButton>
      </form>
      <p className="auth-switch">
        Déjà un compte ? <Link to="/connexion">Se connecter</Link>
      </p>
    </AuthLayout>
  );
}
