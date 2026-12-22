// Pure helpers of the operator platform: French formatting, rule-based summary, urgency order,
// filters, CSV export and statistics. No network, no React: unit-tested in platform.test.js.
import { describeLocation, detectorOf, formatDistance, modelsText } from './alertDisplay.js';
import { reasonLabel } from '../constants/dismissReasons.js';

export const STATUS_LABELS = {
  PENDING_CONFIRMATION: 'En attente',
  CONFIRMED: 'Confirmée',
  DISMISSED: 'Rejetée',
};

export const STATUS_BADGES = {
  PENDING_CONFIRMATION: 'badge-pending',
  CONFIRMED: 'badge-confirmed',
  DISMISSED: 'badge-dismissed',
};

const DATE = new Intl.DateTimeFormat('fr-FR', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  timeZone: 'UTC',
});
const TIME = new Intl.DateTimeFormat('fr-FR', {
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'UTC',
});

// "18/07/2018 à 19:03 UTC"; the contract stores UTC times.
export function formatDateTime(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return `${DATE.format(d)} à ${TIME.format(d)} UTC`;
}

export function formatDay(value) {
  if (!value) return '—';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : d.toISOString().slice(0, 10);
}

// « 0 alerte », « 1 alerte », « 2 alertes » (French: 0 and 1 take the singular)
export function count(n, singular, plural) {
  return `${n} ${n > 1 ? plural : singular}`;
}

export function formatPercent(value, digits = 0) {
  if (value == null || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits).replace('.', ',')} %`;
}

export function formatDuration(ms) {
  if (ms == null || Number.isNaN(ms)) return '—';
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${String(s % 60).padStart(2, '0')} s`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min`;
}

const DIRECTIONS = ['nord', 'nord-est', 'est', 'sud-est', 'sud', 'sud-ouest', 'ouest', 'nord-ouest'];

export function bearingName(deg) {
  if (deg == null || Number.isNaN(deg)) return null;
  return DIRECTIONS[Math.round((((deg % 360) + 360) % 360) / 45) % 8];
}

// One sentence built by fixed rules from the fields of the Alert record.
export function alertSummary(alert) {
  const parts = [
    `Fumée probable détectée par la caméra ${alert.camera_id} le ${formatDateTime(
      alert.t_first_detection,
    )}, avec une confiance de ${formatPercent(alert.confidence)}`,
  ];
  const direction = bearingName(alert.bearing_deg);
  if (direction) {
    parts.push(`en direction du ${direction} (azimut ${Math.round(alert.bearing_deg)}°)`);
  }
  const loc = alert.location;
  if (!loc) {
    parts.push('position non encore estimée');
  } else if (loc.method === 'CAMERA_POSITION') {
    parts.push(
      `position approximative : celle de la caméra, à ± ${formatDistance(loc.uncertainty_m)}`,
    );
  } else {
    parts.push(`position estimée à ± ${formatDistance(loc.uncertainty_m)}`);
  }
  const status = {
    PENDING_CONFIRMATION: 'en attente de décision',
    CONFIRMED: 'confirmée par un opérateur',
    DISMISSED: 'rejetée par un opérateur',
  }[alert.status];
  return `${parts.join(', ')}. Alerte ${status ?? alert.status}.`;
}

// Pending alerts first (most confident, then most recent), then the decided ones by date.
export function sortByUrgency(alerts) {
  const time = (a) => new Date(a.t_first_detection).getTime() || 0;
  return [...alerts].sort((a, b) => {
    const pa = a.status === 'PENDING_CONFIRMATION' ? 0 : 1;
    const pb = b.status === 'PENDING_CONFIRMATION' ? 0 : 1;
    if (pa !== pb) return pa - pb;
    if (pa === 0 && b.confidence !== a.confidence) return b.confidence - a.confidence;
    return time(b) - time(a);
  });
}

// Filters of the alert history page. Dates are YYYY-MM-DD strings (UTC day).
export function filterAlerts(alerts, f = {}) {
  const q = (f.query ?? '').trim().toLowerCase();
  return alerts.filter((a) => {
    if (f.status && a.status !== f.status) return false;
    if (f.camera && a.camera_id !== f.camera) return false;
    if (f.minConfidence != null && a.confidence < f.minConfidence) return false;
    const day = formatDay(a.t_first_detection);
    if (f.from && day < f.from) return false;
    if (f.to && day > f.to) return false;
    if (q) {
      const text = [a.camera_id, a.sequence_id, a.alert_id, STATUS_LABELS[a.status], detectorOf(a.models).short]
        .join(' ')
        .toLowerCase();
      if (!text.includes(q)) return false;
    }
    return true;
  });
}

export function csvCell(value) {
  const text = value == null ? '' : String(value);
  return /[";\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

// CSV for a spreadsheet in French settings: semicolon separator, one line per alert.
export function alertsToCsv(alerts) {
  const header = [
    'alert_id',
    'camera_id',
    'sequence_id',
    'detection_utc',
    'confiance',
    'statut',
    'latitude',
    'longitude',
    'incertitude_m',
    'methode_position',
    'modeles',
  ];
  const rows = alerts.map((a) => [
    a.alert_id,
    a.camera_id,
    a.sequence_id,
    a.t_first_detection,
    a.confidence,
    STATUS_LABELS[a.status] ?? a.status,
    a.location?.lat,
    a.location?.lon,
    a.location?.uncertainty_m,
    a.location?.method,
    modelsText(a.models, { pair: '=', sep: ' ' }),
  ]);
  return [header, ...rows].map((r) => r.map(csvCell).join(';')).join('\n');
}

// Statistics of the analysis page, computed only from the alerts and the decision log.
export function computeStats(alerts, decisions) {
  const byStatus = { PENDING_CONFIRMATION: 0, CONFIRMED: 0, DISMISSED: 0 };
  alerts.forEach((a) => {
    byStatus[a.status] = (byStatus[a.status] ?? 0) + 1;
  });
  const decided = byStatus.CONFIRMED + byStatus.DISMISSED;
  const perDay = {};
  alerts.forEach((a) => {
    const day = formatDay(a.t_first_detection);
    perDay[day] = (perDay[day] ?? 0) + 1;
  });
  const reasons = {};
  const dismissedPerCamera = {};
  const delays = [];
  decisions.forEach((d) => {
    if (d.decision === 'DISMISS') {
      const code = d.reason_code ?? 'non_precise';
      reasons[code] = (reasons[code] ?? 0) + 1;
      if (d.camera_id) dismissedPerCamera[d.camera_id] = (dismissedPerCamera[d.camera_id] ?? 0) + 1;
    }
    if (d.received_at && d.decided_at) {
      const delay = new Date(d.decided_at) - new Date(d.received_at);
      if (delay >= 0) delays.push(delay);
    }
  });
  const sortDesc = (obj) => Object.entries(obj).sort((x, y) => y[1] - x[1]);
  return {
    total: alerts.length,
    byStatus,
    confirmationRate: decided ? byStatus.CONFIRMED / decided : null,
    perDay: Object.entries(perDay).sort(([x], [y]) => (x < y ? -1 : 1)),
    reasons: sortDesc(reasons).map(([code, n]) => [code, reasonLabel(code), n]),
    dismissedPerCamera: sortDesc(dismissedPerCamera),
    meanDecisionDelayMs: delays.length ? delays.reduce((s, x) => s + x, 0) / delays.length : null,
    decisionsWithDelay: delays.length,
  };
}

export { describeLocation };

// Hour of a server timestamp in UTC, like every other time of the platform (not the PC's hour).
export function utcHourLabel(iso) {
  return `${String(new Date(iso).getUTCHours()).padStart(2, '0')} h UTC`;
}

// Time of day of a server timestamp, in UTC, to the second: « 11:40:08 UTC ».
export function utcClock(iso) {
  const d = new Date(iso);
  const two = (n) => String(n).padStart(2, '0');
  return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}:${two(d.getUTCSeconds())} UTC`;
}
