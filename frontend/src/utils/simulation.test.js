import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { SIMULATED_CAMERAS_BADGE, SIMULATED_CAMERAS_NOTICE } from './simulation.js';

const SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const source = (file) => fs.readFileSync(path.join(SRC, file), 'utf-8');

describe('simulated Tunisian cameras', () => {
  it('says « caméras simulées » word for word', () => {
    expect(SIMULATED_CAMERAS_BADGE.toLowerCase()).toBe('caméras simulées');
    expect(SIMULATED_CAMERAS_NOTICE).toContain('aucune caméra n’est installée en Tunisie');
  });
  it('is shown without a click on the home illustration and on the Tunisia page', () => {
    // the home badge sits on the hero illustration; the Tunisia notice is right under the title
    expect(source('components/HeroScene.jsx')).toContain('<span className="hero-sim-badge">{SIMULATED_CAMERAS_BADGE}</span>');
    const tunisia = source('pages/Tunisia.jsx');
    expect(tunisia).toContain('<strong>{SIMULATED_CAMERAS_BADGE}</strong> : {SIMULATED_CAMERAS_NOTICE}');
    expect(tunisia.indexOf('SIMULATED_CAMERAS_NOTICE}')).toBeLessThan(tunisia.indexOf('Étude <strong>qualitative'));
  });
});
