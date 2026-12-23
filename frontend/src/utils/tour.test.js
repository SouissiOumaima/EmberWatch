import { describe, expect, it } from 'vitest';
import { placeBubble, tourSteps } from './tour.js';

const viewport = { width: 1440, height: 900 };
const bubble = { width: 320, height: 160 };

describe('tour', () => {
  it('differs for operators and admins', () => {
    const op = tourSteps('operator').map((s) => s.target);
    const admin = tourSteps('admin').map((s) => s.target);
    expect(op).not.toContain('nav-users');
    expect(admin).toEqual(expect.arrayContaining(['nav-users', 'nav-lab', 'nav-health']));
    expect(admin.length).toBeGreaterThan(op.length);
    expect(op.at(-1)).toBe('help');
  });
  it('puts the bubble right of a menu item', () => {
    const p = placeBubble({ left: 10, right: 240, top: 100, bottom: 140, width: 230, height: 40 }, bubble, viewport);
    expect(p).toEqual({ left: 252, top: 40, side: 'right' });
  });
  it('goes below a wide target and stays on screen', () => {
    const p = placeBubble({ left: 300, right: 1400, top: 100, bottom: 500, width: 1100, height: 400 }, bubble, viewport);
    expect(p.side).toBe('bottom');
    expect(p.left + bubble.width).toBeLessThanOrEqual(viewport.width - 8);
  });
  it('goes above a target at the bottom, and centres without target', () => {
    const p = placeBubble({ left: 1200, right: 1430, top: 800, bottom: 890, width: 230, height: 90 }, bubble, viewport);
    expect(p.side).toBe('top');
    expect(p.top).toBe(800 - 12 - 160);
    expect(placeBubble(null, bubble, viewport)).toEqual({ left: 560, top: 370, side: 'center' });
  });
});
