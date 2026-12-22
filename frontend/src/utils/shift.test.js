import { describe, expect, it } from 'vitest';
import { endOfMinute, formatDelay, fromUtcInput, median, shiftReport, utcInput } from './shift.js';

const T = (m, s = 0) => `2026-12-18T10:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}Z`;
const alerts = [
  { alert_id: 'a', camera_id: 'A', status: 'CONFIRMED' },
  { alert_id: 'b', camera_id: 'B', status: 'DISMISSED' },
  { alert_id: 'c', camera_id: 'C', status: 'PENDING_CONFIRMATION', received_at: T(30) },
  { alert_id: 'd', camera_id: 'D', status: 'PENDING_CONFIRMATION' }, // reception unknown
  { alert_id: 'e', camera_id: 'E', status: 'CONFIRMED' },
];
const decisions = [
  { alert_id: 'a', received_at: T(0), decided_at: T(1, 30), operator: 'amel', decision: 'CONFIRM' },
  { alert_id: 'b', received_at: T(10), decided_at: T(10, 40), operator: 'sami', reason_code: 'haze' },
  { alert_id: 'e', received_at: T(50), decided_at: T(51), operator: 'amel' },
];

describe('shiftReport', () => {
  it('keeps the alerts received in the period, with their decision delay', () => {
    const r = shiftReport(alerts, decisions, T(0), T(40));
    expect(r.rows.map((x) => x.alert_id)).toEqual(['a', 'b', 'c']);
    expect(r.rows.map((x) => x.delay_s)).toEqual([90, 40, null]);
    expect([r.total, r.confirmed, r.dismissed, r.pending, r.unrecorded]).toEqual([3, 1, 1, 1, 1]);
    expect(r.median_delay_s).toBe(65);
    expect(r.max_delay_s).toBe(90);
    expect(r.operators).toEqual({ amel: 1, sami: 1 });
  });
  it('filters by operator', () => {
    const r = shiftReport(alerts, decisions, T(0), T(59), 'amel');
    expect(r.rows.map((x) => x.alert_id)).toEqual(['a', 'e']);
  });
  it('counts a pending alert from its reception time on the timeline', () => {
    // GET /decisions has no row for a pending alert: before, it was left out as « unrecorded »
    const r = shiftReport(alerts, decisions, T(0), T(40), '', new Map([['d', T(20)]]));
    expect(r.rows.map((x) => x.alert_id)).toEqual(['a', 'b', 'd', 'c']);
    expect([r.total, r.pending, r.unrecorded]).toEqual([4, 2, 0]);
  });
  it('is empty, not invented, when nothing happened', () => {
    const r = shiftReport(alerts, decisions, '2020-01-01T00:00:00Z', '2020-01-02T00:00:00Z');
    expect(r.total).toBe(0);
    expect(r.median_delay_s).toBeNull();
    expect(r.max_delay_s).toBeNull();
  });
});

describe('helpers', () => {
  it('median and delays', () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([])).toBeNull();
    expect(formatDelay(42)).toBe('42 s');
    expect(formatDelay(65)).toBe('1 min 05 s');
    expect(formatDelay(7380)).toBe('2 h 03 min');
    expect(formatDelay(null)).toBe('—');
  });
});

describe('report period in UTC', () => {
  it('includes the whole last minute of a datetime-local value', () => {
    expect(endOfMinute('2026-12-21T22:09')).toBe('2026-12-21T22:09:59.999Z');
  });
  it('reads and writes the fields in UTC, whatever the time zone of the computer', () => {
    expect(utcInput(new Date('2026-12-22T14:42:31Z'))).toBe('2026-12-22T14:42');
    expect(fromUtcInput('2026-12-22T02:42')).toBe('2026-12-22T02:42:00.000Z');
    expect(fromUtcInput('')).toBeNull();
    expect(endOfMinute('')).toBeNull();
  });
});
