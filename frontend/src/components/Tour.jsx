// Animated guided tour: a spotlight on each zone and a bubble pointing at it.
// Shown once at the first login (per account), can be turned off, relaunched from « Aide ».
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import { placeBubble, tourSteps } from '../utils/tour.js';

const BUBBLE = { width: 320, height: 170 };

function targetRect(name) {
  const el = [...document.querySelectorAll(`[data-tour="${name}"]`)].find((e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden';
  });
  if (!el) return null;
  el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  const r = el.getBoundingClientRect();
  return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height };
}

export default function Tour({ role, onClose }) {
  const steps = tourSteps(role);
  const [index, setIndex] = useState(0);
  const [rect, setRect] = useState(null);
  const [dontShow, setDontShow] = useState(true);
  const bubbleRef = useRef(null);
  const step = steps[index];

  const measure = useCallback(() => setRect(targetRect(step.target)), [step.target]);
  useLayoutEffect(measure, [measure]);
  useEffect(() => {
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [measure]);

  const finish = useCallback(() => onClose(dontShow), [onClose, dontShow]);
  useEffect(() => {
    bubbleRef.current?.focus();
  }, [index]);
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') finish();
      if (e.key === 'ArrowRight' && index < steps.length - 1) setIndex((i) => i + 1);
      if (e.key === 'ArrowLeft' && index > 0) setIndex((i) => i - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [finish, index, steps.length]);

  const viewport = { width: window.innerWidth, height: window.innerHeight };
  const bubble = { width: Math.min(BUBBLE.width, viewport.width - 16), height: BUBBLE.height };
  const pos = placeBubble(rect, bubble, viewport);
  const pad = 6;

  return (
    <div className="tour" role="presentation">
      <motion.div
        className="tour-spot"
        initial={false}
        animate={
          rect
            ? { left: rect.left - pad, top: rect.top - pad, width: rect.width + 2 * pad, height: rect.height + 2 * pad, opacity: 1 }
            : { left: viewport.width / 2, top: viewport.height / 2, width: 0, height: 0, opacity: 1 }
        }
        transition={{ type: 'spring', stiffness: 260, damping: 30 }}
      />
      <AnimatePresence mode="wait">
        <motion.div
          key={index}
          ref={bubbleRef}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby="tour-title"
          className={`tour-bubble tour-${pos.side}`}
          style={{ left: pos.left, top: pos.top, width: bubble.width }}
          initial={{ opacity: 0, scale: 0.96, y: 6 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.98 }}
          transition={{ duration: 0.22 }}
        >
          <button type="button" className="icon-btn tour-close" onClick={finish} aria-label="Fermer la visite">
            <X size={16} />
          </button>
          <span className="tour-count small muted">
            Étape {index + 1} sur {steps.length}
          </span>
          <h2 id="tour-title">{step.title}</h2>
          <p>{step.text}</p>
          <div className="tour-foot">
            <label className="small">
              <input type="checkbox" checked={dontShow} onChange={(e) => setDontShow(e.target.checked)} /> Ne plus afficher
            </label>
            <div className="actions">
              {index > 0 && (
                <button type="button" className="btn btn-sm" onClick={() => setIndex(index - 1)}>
                  Précédent
                </button>
              )}
              {index < steps.length - 1 ? (
                <button type="button" className="btn btn-sm btn-primary" onClick={() => setIndex(index + 1)}>
                  Suivant
                </button>
              ) : (
                <button type="button" className="btn btn-sm btn-primary" onClick={finish}>
                  Terminer
                </button>
              )}
            </div>
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
