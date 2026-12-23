// Light motion helpers on top of framer-motion. All of them respect prefers-reduced-motion:
// the content is then shown at once, without movement.
import { useEffect, useRef, useState } from 'react';
import { animate, motion, useInView, useReducedMotion } from 'framer-motion';

export const EASE = [0.22, 1, 0.36, 1];

// Fades and slides a block in when it enters the viewport (once).
export function Reveal({ children, delay = 0, y = 16, as = 'div', className, ...rest }) {
  const still = useReducedMotion();
  const Tag = motion[as];
  return (
    <Tag
      className={className}
      initial={still ? false : { opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '0px 0px -12% 0px' }}
      transition={{ duration: 0.6, delay, ease: EASE }}
      {...rest}
    >
      {children}
    </Tag>
  );
}

// Counts from 0 to `value` when it becomes visible; `format` turns the number into text.
export function Counter({ value, format, duration = 1.4 }) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: '0px 0px -10% 0px' });
  const still = useReducedMotion();
  const [shown, setShown] = useState(still ? value : 0);

  useEffect(() => {
    if (!inView || still) {
      if (still) setShown(value);
      return undefined;
    }
    const controls = animate(0, value, { duration, ease: EASE, onUpdate: setShown });
    return () => controls.stop();
  }, [inView, still, value, duration]);

  return (
    <span ref={ref} className="num">
      {format(shown)}
    </span>
  );
}

// Types `text` letter by letter, then calls `onDone`. Screen readers get the whole text at once.
export function Typewriter({ text, speed = 48, startDelay = 250, onDone }) {
  const still = useReducedMotion();
  const [count, setCount] = useState(still ? text.length : 0);
  const done = count >= text.length;

  useEffect(() => {
    if (still) {
      setCount(text.length);
      return undefined;
    }
    let i = 0;
    let timer = null;
    const tick = () => {
      i += 1;
      setCount(i);
      if (i < text.length) timer = window.setTimeout(tick, speed);
    };
    timer = window.setTimeout(tick, startDelay);
    return () => window.clearTimeout(timer);
  }, [text, speed, startDelay, still]);

  useEffect(() => {
    if (done && onDone) onDone();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done]);

  return (
    <>
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">
        {text.slice(0, count)}
        <span className={`caret${done ? ' caret-done' : ''}`} />
      </span>
    </>
  );
}

// Page content: fades up a little at each change of route.
export function PageTransition({ children, routeKey }) {
  const still = useReducedMotion();
  return (
    <motion.div
      key={routeKey}
      className="page"
      initial={still ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: EASE }}
    >
      {children}
    </motion.div>
  );
}
