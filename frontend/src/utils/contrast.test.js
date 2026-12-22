import { describe, expect, it } from 'vitest';
import { contrastRatio, THEMES } from './contrast.js';

describe('contrastRatio', () => {
  it('matches the WCAG reference values', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contrastRatio('#777777', '#ffffff')).toBeCloseTo(4.48, 2);
    expect(contrastRatio('#123456', '#123456')).toBe(1);
  });
});

describe.each(Object.entries(THEMES))('theme %s meets WCAG AA', (name, t) => {
  it.each(['bg', 'surface', 'surface-2'])('text and muted text on %s', (background) => {
    expect(contrastRatio(t.text, t[background])).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(t.muted, t[background])).toBeGreaterThanOrEqual(4.5);
  });
  it('links, accent buttons and status colours', () => {
    expect(contrastRatio(t.green, t.surface)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(t.onAccent, t.green)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(t.amber, t.surface)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio('#ffffff', t.red)).toBeGreaterThanOrEqual(4.5); // alert buttons
    // the alert red is used for large figures and badges: 3:1 for large text
    expect(contrastRatio(t.red, t.surface)).toBeGreaterThanOrEqual(name === 'light' ? 4.5 : 3);
  });
});
