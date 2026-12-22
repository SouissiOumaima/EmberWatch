import { describe, expect, it } from 'vitest';
import { advance, replayEvents, stateAt, timeBounds } from './replay.js';

const T = (s) => `2026-12-18T10:00:${String(s).padStart(2, '0')}Z`;
const timeline = [
  { alert_id: 'a', status: 'CONFIRMED', received_at: T(0), decided_at: T(30) },
  { alert_id: 'b', status: 'DISMISSED', received_at: T(10), decided_at: T(20) },
  { alert_id: 'c', status: 'PENDING_CONFIRMATION', received_at: T(40), decided_at: null },
  { alert_id: 'd', status: 'CONFIRMED', received_at: null, decided_at: null }, // not recorded
];
const at = (s) => new Date(T(s)).getTime();

describe('replay', () => {
  it('spans the first reception to the last event', () => {
    expect(timeBounds(timeline)).toEqual({ start: at(0), end: at(40) });
    expect(timeBounds([])).toBeNull();
  });
  it('shows each alert pending until its decision', () => {
    expect(stateAt(timeline, at(5)).map((e) => [e.alert_id, e.status])).toEqual([['a', 'PENDING_CONFIRMATION']]);
    expect(stateAt(timeline, at(25)).map((e) => e.status)).toEqual(['PENDING_CONFIRMATION', 'DISMISSED']);
    expect(stateAt(timeline, at(40)).map((e) => e.status)).toEqual(['CONFIRMED', 'DISMISSED', 'PENDING_CONFIRMATION']);
  });
  it('lists the events in time order', () => {
    expect(replayEvents(timeline).map((e) => `${e.alert.alert_id}:${e.kind}`)).toEqual([
      'a:received',
      'b:received',
      'b:DISMISSED',
      'a:CONFIRMED',
      'c:received',
    ]);
  });
  it('advances with the speed and stops at the end', () => {
    expect(advance(0, 100, 10, 5000)).toBe(1000);
    expect(advance(4900, 100, 10, 5000)).toBe(5000);
  });
});
