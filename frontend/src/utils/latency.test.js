import { describe, expect, it } from 'vitest';
import { LATENCY_REFERENCE, latencyRangeText, latencySourceText } from './latency.js';

describe('reference latency', () => {
  it('states the measured range of the 18/12 trials', () => {
    expect(latencyRangeText()).toBe('99 à 305 ms');
    expect(LATENCY_REFERENCE.minMs).toBeLessThan(LATENCY_REFERENCE.maxMs);
  });

  it('gives the count, the definition and the requirement', () => {
    const text = latencySourceText();
    expect(text).toContain('9 alertes sur 3 essais');
    expect(text).toContain("entre l'image traitée et l'alerte à l'écran");
    expect(text).toContain('exigence : 10 s');
  });
});
