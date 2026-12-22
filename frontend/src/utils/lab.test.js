import { describe, expect, it } from 'vitest';
import { decimalFr, nearestIndex, niceTicks, scale } from './lab.js';

const points = [{ threshold: 0.1 }, { threshold: 0.15 }, { threshold: 0.2 }];

describe('lab helpers', () => {
  it('snaps to an evaluated threshold', () => {
    expect(nearestIndex(points, 0.1534)).toBe(1);
    expect(nearestIndex(points, 0.125)).toBe(0); // tie: the lower one
    expect(nearestIndex(points, 0.9)).toBe(2);
  });
  it('scales and ticks', () => {
    expect(scale([0, 10], [100, 0])(5)).toBe(50);
    expect(scale([1, 1], [0, 10])(1)).toBe(0);
    expect(niceTicks(35)).toEqual([0, 10, 20, 30, 40]);
    expect(niceTicks(1)).toEqual([0, 0.25, 0.5, 0.75, 1]);
    expect(niceTicks(0)).toEqual([0, 1]);
  });
  it('formats in French', () => {
    expect(decimalFr(0.1534, 4)).toBe('0,1534');
    expect(decimalFr(null)).toBe('—');
  });
});
