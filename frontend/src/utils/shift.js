// Shift report: alerts received during a period, the decisions taken and the time they took.
const ms = (v) => (v ? new Date(v).getTime() : null);

export function median(values) {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

// `alerts`: Alert records; `decisions`: GET /decisions rows (received_at, decided_at, operator…),
// which list decided alerts only; `receivedById`: reception times of every alert, decided or not
// (GET /alerts-timeline), so that a pending alert is counted too.
// An alert belongs to the shift when it was received in [from, to]; one with no reception time
// (not recorded by this server) is left out and counted apart.

// The period fields are in UTC, like every time of the platform: value of a datetime-local
// field <-> instant.
export function utcInput(date) {
  return date.toISOString().slice(0, 16);
}

// null when the field is empty or incomplete
export function fromUtcInput(value) {
  // checked by hand: V8 reads ':00Z' as 1 January 2000 instead of an invalid date
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value ?? '')) return null;
  const d = new Date(`${value}:00Z`);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

// A datetime-local field has minute precision: its end includes the whole minute, so an alert
// received during the current minute is not left out of a report that ends "now".
export function endOfMinute(utcValue) {
  const start = fromUtcInput(utcValue);
  return start && new Date(new Date(start).getTime() + 59_999).toISOString();
}

export function shiftReport(alerts, decisions, from, to, operator = '', receivedById = new Map()) {
  const start = ms(from);
  const end = ms(to);
  const byAlert = new Map(decisions.map((d) => [d.alert_id, d]));
  const rows = [];
  let unrecorded = 0;
  alerts.forEach((a) => {
    const d = byAlert.get(a.alert_id);
    const received = ms(d?.received_at ?? receivedById.get(a.alert_id) ?? a.received_at);
    if (received == null) {
      unrecorded += 1;
      return;
    }
    if (received < start || received > end) return;
    if (operator && d?.operator !== operator) return;
    const decided = ms(d?.decided_at);
    rows.push({
      alert_id: a.alert_id,
      camera_id: a.camera_id,
      status: a.status,
      received_at: received,
      decided_at: decided,
      operator: d?.operator ?? null,
      reason_code: d?.reason_code ?? null,
      delay_s: decided != null ? Math.max(0, (decided - received) / 1000) : null,
    });
  });
  rows.sort((x, y) => x.received_at - y.received_at);
  const delays = rows.map((r) => r.delay_s).filter((v) => v != null);
  const operators = {};
  rows.forEach((r) => {
    if (r.operator) operators[r.operator] = (operators[r.operator] ?? 0) + 1;
  });
  return {
    rows,
    unrecorded,
    total: rows.length,
    confirmed: rows.filter((r) => r.status === 'CONFIRMED').length,
    dismissed: rows.filter((r) => r.status === 'DISMISSED').length,
    pending: rows.filter((r) => r.status === 'PENDING_CONFIRMATION').length,
    median_delay_s: median(delays),
    max_delay_s: delays.length ? Math.max(...delays) : null,
    operators,
  };
}

// « 1 min 05 s », « 42 s », « 2 h 03 min »
export function formatDelay(seconds) {
  if (seconds == null) return '—';
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} min`;
}
