// Replay of the recorded alerts: what the control room showed at time t (platform clock).
const ms = (v) => (v ? new Date(v).getTime() : null);

// Start and end of the recording: first reception, last reception or decision.
export function timeBounds(timeline) {
  const times = timeline.flatMap((e) => [ms(e.received_at), ms(e.decided_at)]).filter((t) => t != null);
  if (times.length === 0) return null;
  return { start: Math.min(...times), end: Math.max(...times) };
}

// Alerts visible at t, with the status they had then (pending until their decision).
export function stateAt(timeline, t) {
  return timeline
    .filter((e) => ms(e.received_at) != null && ms(e.received_at) <= t)
    .map((e) => ({
      ...e,
      status: ms(e.decided_at) != null && ms(e.decided_at) <= t ? e.status : 'PENDING_CONFIRMATION',
    }));
}

// Events (reception, decision) in time order, for the log beside the map.
export function replayEvents(timeline) {
  const events = [];
  timeline.forEach((e) => {
    if (e.received_at) events.push({ at: ms(e.received_at), kind: 'received', alert: e });
    if (e.decided_at) events.push({ at: ms(e.decided_at), kind: e.status, alert: e });
  });
  return events.sort((a, b) => a.at - b.at);
}

// Next time after one tick of `tickMs` real milliseconds at `speed`, stopping at the end.
export function advance(t, tickMs, speed, end) {
  return Math.min(end, t + tickMs * speed);
}

export const SPEEDS = [1, 2, 5, 10, 30, 60];
