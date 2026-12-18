import { describe, expect, it } from 'vitest';
import { initials, isValidEmail, passwordChecks } from './accounts.js';

const failed = (password) => passwordChecks(password).filter((c) => !c.ok).map((c) => c.id);

describe('passwordChecks', () => {
  it('accepts a long password with letters and digits', () => {
    expect(failed('foret-nord-2026')).toEqual([]);
  });

  it('names each missing rule, like the backend', () => {
    expect(failed('court1')).toEqual(['length']);
    expect(failed('sanschiffreici')).toEqual(['digit']);
    expect(failed('1234567890')).toEqual(['letter']);
    expect(failed('a1'.repeat(40))).toEqual(['bytes']);
  });
});

describe('isValidEmail and initials', () => {
  it('checks the shape of an e-mail address', () => {
    expect(isValidEmail(' amel@example.org ')).toBe(true);
    expect(isValidEmail('pas-une-adresse')).toBe(false);
  });

  it('gives two letters for the avatar', () => {
    expect(initials('Opérateur de démo')).toBe('OD');
    expect(initials('admin')).toBe('AD');
    expect(initials('')).toBe('?');
  });
});
