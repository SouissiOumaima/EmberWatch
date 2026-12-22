// Small notifications in the bottom-right corner: `toast({ tone, title, description, action })`.
// They close by themselves after a few seconds (longer for a new alert) and are read out by
// screen readers.
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, BellRing, CheckCircle2, Info, X } from 'lucide-react';
import { EASE } from './motion.jsx';

const ToastContext = createContext(() => {});
const ICONS = { info: Info, success: CheckCircle2, error: AlertTriangle, alert: BellRing };
const DURATION = { info: 4500, success: 4500, error: 7000, alert: 9000 };

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id) => setToasts((list) => list.filter((t) => t.id !== id)), []);

  const toast = useCallback(
    ({ tone = 'info', title, description, action }) => {
      const id = nextId.current++;
      setToasts((list) => [...list.slice(-3), { id, tone, title, description, action }]);
      window.setTimeout(() => dismiss(id), DURATION[tone] ?? 4500);
      return id;
    },
    [dismiss],
  );

  const value = useMemo(() => toast, [toast]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <ol className="toasts" aria-live="polite" aria-label="Notifications">
        <AnimatePresence initial={false}>
          {toasts.map((t) => {
            const Icon = ICONS[t.tone] ?? Info;
            return (
              <motion.li
                key={t.id}
                layout
                className={`toast toast-${t.tone}`}
                role={t.tone === 'error' ? 'alert' : 'status'}
                initial={{ opacity: 0, y: 14, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, x: 24, transition: { duration: 0.18 } }}
                transition={{ duration: 0.28, ease: EASE }}
              >
                <Icon size={18} className="toast-icon" aria-hidden="true" />
                <div>
                  <strong>{t.title}</strong>
                  {t.description && <p>{t.description}</p>}
                  {t.action && (
                    <button
                      type="button"
                      className="btn btn-sm toast-action"
                      onClick={() => {
                        t.action.onClick();
                        dismiss(t.id);
                      }}
                    >
                      {t.action.label}
                    </button>
                  )}
                </div>
                <button type="button" className="icon-btn" onClick={() => dismiss(t.id)} aria-label="Fermer la notification">
                  <X size={15} />
                </button>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ol>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
