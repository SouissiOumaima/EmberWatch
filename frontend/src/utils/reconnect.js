// WebSocket with automatic reconnection and exponential backoff.
//
// Status values: 'connecting' (first attempt), 'open', 'reconnecting' (waiting or retrying
// after a drop), 'closed' (closed by the caller, no more retries).

export const BACKOFF = { baseMs: 1000, factor: 2, maxMs: 30000, jitter: 0.2 };

// Delay before reconnection attempt number `attempt` (0 for the first retry):
// base * factor^attempt, capped at max, with +/- jitter so that many clients
// do not reconnect at the same instant after a server restart.
export function backoffDelay(attempt, options = BACKOFF, random = Math.random) {
  const { baseMs, factor, maxMs, jitter } = { ...BACKOFF, ...options };
  const raw = Math.min(maxMs, baseMs * factor ** attempt);
  const spread = raw * jitter * (2 * random() - 1);
  return Math.max(0, Math.round(Math.min(maxMs, raw + spread)));
}

export function createReconnectingSocket({
  url,
  onMessage,
  onStatus = () => {},
  WebSocketImpl = globalThis.WebSocket,
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (id) => clearTimeout(id),
  backoff = BACKOFF,
  random = Math.random,
}) {
  let socket = null;
  let timer = null;
  let attempt = 0;
  let stopped = false;

  const setStatus = (status, extra = {}) => onStatus({ status, attempt, ...extra });

  function connect() {
    setStatus(attempt === 0 ? 'connecting' : 'reconnecting');
    socket = new WebSocketImpl(url);
    socket.onopen = () => {
      attempt = 0;
      setStatus('open');
    };
    socket.onmessage = (event) => {
      try {
        onMessage(JSON.parse(event.data));
      } catch {
        // ignore malformed messages, keep the connection
      }
    };
    socket.onclose = () => {
      socket = null;
      if (stopped) return;
      const delayMs = backoffDelay(attempt, backoff, random);
      attempt += 1;
      setStatus('reconnecting', { delayMs });
      timer = setTimer(() => {
        timer = null;
        connect();
      }, delayMs);
    };
    // An error is always followed by close, where the retry is scheduled.
    socket.onerror = () => {};
  }

  connect();

  return () => {
    stopped = true;
    if (timer !== null) clearTimer(timer);
    if (socket) socket.close();
    onStatus({ status: 'closed', attempt });
  };
}
