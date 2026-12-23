// Small reusable building blocks: one look for every page.
import { useEffect } from 'react';
import { AlertTriangle, CheckCircle2, Info, Inbox, X } from 'lucide-react';
import { STATUS_BADGES, STATUS_LABELS } from '../utils/platform.js';

// Grey placeholder blocks while data loads; screen readers hear `label`.
export function Loading({ label = 'Chargement…', variant = 'lines', rows = 4 }) {
  if (variant === 'spinner') {
    return (
      <div className="loading" role="status" aria-live="polite">
        <span className="spinner" aria-hidden="true" />
        {label}
      </div>
    );
  }
  return (
    <div role="status" aria-live="polite" className="skeleton-stack">
      <span className="sr-only">{label}</span>
      {variant === 'cards' ? (
        <div className="skeleton-grid" aria-hidden="true">
          {Array.from({ length: rows }, (_, i) => (
            <span key={i} className="skeleton" style={{ height: 96 }} />
          ))}
        </div>
      ) : (
        Array.from({ length: rows }, (_, i) => (
          <span
            key={i}
            aria-hidden="true"
            className="skeleton"
            style={{ height: i === 0 ? 38 : 30, width: i === 0 ? '100%' : `${92 - ((i * 13) % 30)}%` }}
          />
        ))
      )}
    </div>
  );
}

export function Skeleton({ height = 16, width = '100%', radius }) {
  return <span className="skeleton" aria-hidden="true" style={{ height, width, borderRadius: radius }} />;
}

// `heading`: the title is the page's own heading (a page that shows nothing else)
export function EmptyState({ icon: Icon = Inbox, title, children, heading = false }) {
  return (
    <div className="empty">
      <Icon size={32} aria-hidden="true" />
      {heading ? (
        <h1 className="empty-title">{title}</h1>
      ) : (
        <p>
          <strong>{title}</strong>
        </p>
      )}
      {children && <p className="small">{children}</p>}
    </div>
  );
}

const NOTICE = {
  info: { cls: 'notice', Icon: Info },
  error: { cls: 'notice notice-error', Icon: AlertTriangle },
  warning: { cls: 'notice notice-warning', Icon: AlertTriangle },
  success: { cls: 'notice notice-success', Icon: CheckCircle2 },
};

export function Notice({ kind = 'info', children }) {
  const { cls, Icon } = NOTICE[kind] ?? NOTICE.info;
  return (
    <div className={cls} role={kind === 'error' ? 'alert' : kind === 'success' ? 'status' : undefined}>
      <Icon size={16} aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}

export function StatusBadge({ status }) {
  return <span className={`badge ${STATUS_BADGES[status] ?? 'badge-info'}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function StatCard({ icon: Icon, label, value, hint, tone }) {
  return (
    <div className="card stat">
      <span className="stat-label">
        {Icon && <Icon size={16} aria-hidden="true" />}
        {label}
      </span>
      <span className="stat-value" style={tone ? { color: `var(--${tone})` } : undefined}>
        {value}
      </span>
      {hint && <span className="muted small">{hint}</span>}
    </div>
  );
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {children && <div className="actions">{children}</div>}
    </div>
  );
}

export function Modal({ title, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="card modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="page-header" style={{ marginBottom: '0.75rem' }}>
          <h2>{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Fermer">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

const CONNECTION_TEXT = {
  open: 'En direct',
  connecting: 'Connexion…',
  reconnecting: 'Reconnexion',
  mock: 'Mode démo (données fictives)',
  closed: 'Hors ligne',
};

export function ConnectionIndicator({ state }) {
  let text = CONNECTION_TEXT[state.status] ?? state.status;
  if (state.status === 'reconnecting' && state.delayMs != null) {
    text = `Reconnexion dans ${Math.ceil(state.delayMs / 1000)} s (essai ${state.attempt})`;
  }
  return (
    <span className={`connection connection-${state.status}`} role="status" aria-live="polite">
      <span className="connection-dot" aria-hidden="true" />
      <span className="connection-label">{text}</span>
    </span>
  );
}
