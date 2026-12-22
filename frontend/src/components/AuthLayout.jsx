// Split screen of the account pages: animated forest on the left, the form on the right.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { AlertCircle, Eye, EyeOff, Moon, Sun } from 'lucide-react';
import { usePrefs } from '../state/session.jsx';
import ForestScene from './ForestScene.jsx';
import { EASE } from './motion.jsx';
import { SaherMark } from './brand/SaherLogo.jsx';
import { HOME_TITLE } from '../utils/pageTitle.js';

export function AuthLayout({ children }) {
  const { theme, toggleTheme } = usePrefs();
  const still = useReducedMotion();
  return (
    <div className="auth">
      <aside className="auth-visual">
        <Link to="/" className="brand">
          <SaherMark size={30} className="brand-svg" />
          <span className="brand-name">Saher</span>
        </Link>
        <motion.blockquote
          className="auth-quote"
          initial={still ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.2, ease: EASE }}
        >
          <p>« Chaque minute gagnée sur un départ de feu protège la forêt. »</p>
          <footer>{HOME_TITLE}</footer>
        </motion.blockquote>
        <div className="auth-scene">
          <ForestScene />
        </div>
      </aside>
      <main className="auth-panel">
        <div className="auth-tools">
          <Link to="/" className="btn btn-ghost btn-sm">
            Accueil
          </Link>
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </div>
        <motion.div
          className="auth-form"
          initial={still ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: EASE }}
        >
          {children}
        </motion.div>
      </main>
    </div>
  );
}

// Text field with a floating label; `error` is shown under it and linked for screen readers.
export function FloatField({ id, label, error, toggle, 'aria-describedby': describedBy, ...input }) {
  const described = [error ? `${id}-error` : null, describedBy].filter(Boolean).join(' ');
  return (
    <div className={`float-field${error ? ' invalid' : ''}${toggle ? ' has-toggle' : ''}`}>
      <input
        id={id}
        placeholder=" "
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={described || undefined}
        {...input}
      />
      <label htmlFor={id}>{label}</label>
      {toggle}
      {error && (
        <div className="field-error" id={`${id}-error`}>
          <AlertCircle size={14} aria-hidden="true" /> {error}
        </div>
      )}
    </div>
  );
}

export function PasswordField(props) {
  const [visible, setVisible] = useState(false);
  return (
    <FloatField
      {...props}
      type={visible ? 'text' : 'password'}
      toggle={
        <button
          type="button"
          className="icon-btn toggle"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
          aria-pressed={visible}
        >
          {visible ? <EyeOff size={18} /> : <Eye size={18} />}
        </button>
      }
    />
  );
}

export function SubmitButton({ busy, busyLabel, children }) {
  return (
    <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={busy} aria-busy={busy}>
      {busy ? (
        <>
          <span className="spinner" aria-hidden="true" /> {busyLabel}
        </>
      ) : (
        children
      )}
    </button>
  );
}
