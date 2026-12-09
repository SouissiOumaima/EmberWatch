import { useEffect, useState } from 'react';

const LABELS = {
  mock: 'Mock data (no live feed)',
  connecting: 'Connecting…',
  open: 'Live',
  reconnecting: 'Reconnecting',
  closed: 'Disconnected',
};

// Visible state of the live alert feed (WebSocket), with a countdown while reconnecting.
export default function ConnectionStatus({ state }) {
  const { status = 'connecting', attempt = 0, delayMs, since } = state ?? {};
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (status !== 'reconnecting' || delayMs == null) return undefined;
    const id = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(id);
  }, [status, delayMs]);

  let detail = '';
  if (status === 'reconnecting' && delayMs != null && since != null) {
    const left = Math.max(0, Math.ceil((since + delayMs - now) / 1000));
    detail = left > 0 ? ` in ${left} s (attempt ${attempt})` : ` (attempt ${attempt})`;
  }

  return (
    <span className={`connection connection-${status}`} role="status" aria-live="polite">
      <span className="connection-dot" aria-hidden="true" />
      {LABELS[status] ?? status}
      {detail}
    </span>
  );
}
