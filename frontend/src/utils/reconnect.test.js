import { describe, expect, it } from 'vitest';
import { BACKOFF, backoffDelay, createReconnectingSocket } from './reconnect.js';

class FakeSocket {
  static instances = [];

  constructor(url) {
    this.url = url;
    this.closed = false;
    FakeSocket.instances.push(this);
  }

  close() {
    this.closed = true;
    this.onclose?.();
  }

  // test helpers
  open() {
    this.onopen?.();
  }

  drop() {
    this.onclose?.();
  }

  send(data) {
    this.onmessage?.({ data });
  }
}

function harness() {
  FakeSocket.instances = [];
  const timers = [];
  const statuses = [];
  const messages = [];
  const close = createReconnectingSocket({
    url: 'ws://test/ws/alerts',
    onMessage: (m) => messages.push(m),
    onStatus: (s) => statuses.push(s),
    WebSocketImpl: FakeSocket,
    setTimer: (fn, ms) => timers.push({ fn, ms }) - 1,
    clearTimer: (id) => {
      timers[id] = null;
    },
    random: () => 0.5, // no jitter
  });
  return { close, timers, statuses, messages, sockets: FakeSocket.instances };
}

describe('backoffDelay', () => {
  it('doubles from the base delay and stops at the cap', () => {
    const noJitter = () => 0.5;
    const delays = [0, 1, 2, 3, 4, 5, 6].map((a) => backoffDelay(a, BACKOFF, noJitter));
    expect(delays).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000]);
  });

  it('keeps the jitter within +/- 20 % and under the cap', () => {
    expect(backoffDelay(1, BACKOFF, () => 0)).toBe(1600);
    expect(backoffDelay(1, BACKOFF, () => 1)).toBe(2400);
    expect(backoffDelay(10, BACKOFF, () => 1)).toBe(30000);
  });
});

describe('createReconnectingSocket', () => {
  it('reports connecting then open and forwards parsed messages', () => {
    const h = harness();
    h.sockets[0].open();
    h.sockets[0].send(JSON.stringify({ alert_id: 'a' }));
    h.sockets[0].send('not json'); // ignored, connection kept
    expect(h.statuses.map((s) => s.status)).toEqual(['connecting', 'open']);
    expect(h.messages).toEqual([{ alert_id: 'a' }]);
  });

  it('reconnects with growing delays and resets the backoff once open', () => {
    const h = harness();
    h.sockets[0].drop();
    expect(h.timers[0].ms).toBe(1000);
    h.timers[0].fn();
    h.sockets[1].drop();
    expect(h.timers[1].ms).toBe(2000);
    h.timers[1].fn();
    h.sockets[2].open();
    h.sockets[2].drop();
    expect(h.timers[2].ms).toBe(1000); // back to the base delay after a success
    expect(h.sockets).toHaveLength(3);
    expect(h.statuses.filter((s) => s.status === 'reconnecting').length).toBeGreaterThan(0);
  });

  it('stops retrying once closed by the caller', () => {
    const h = harness();
    h.sockets[0].drop();
    h.close();
    expect(h.timers[0]).toBeNull(); // pending retry cancelled
    expect(h.statuses.at(-1).status).toBe('closed');

    const h2 = harness();
    h2.sockets[0].open();
    h2.close();
    expect(h2.sockets[0].closed).toBe(true);
    expect(h2.timers).toHaveLength(0); // no retry after a deliberate close
  });
});
