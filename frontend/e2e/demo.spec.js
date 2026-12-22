// End-to-end check of the defence demo (docs/demo.md): scripts/frame_detection/demo_replay.py
// replays a FIgLib test sequence, the k-of-n rule fires, and the alert reaches the dashboard
// through the WebSocket, without reloading the page. Uses the cached detections (no GPU).
// Skipped when the FIgLib frames or the detection cache are not on disk (data are not in Git).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { API_PORT } from '../playwright.config.js';
import { expect, login, test } from './helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const SHOTS = path.join(REPO, 'data', 'interim', 'screenshots');
const FRAMES = path.join(REPO, 'data', 'interim', 'figlib_1040x1856');
const CACHE = path.join(REPO, 'data', 'interim', 'frame_detection', 'figlib_detections_test.csv');
const PYTHON = process.env.PYTHON ?? 'python';
const SEQUENCE = '20180718_FIRE_syp-w-mobo-c';
const CAMERA = 'syp-w-mobo-c';

test.skip(
  !fs.existsSync(path.join(FRAMES, SEQUENCE)) || !fs.existsSync(CACHE),
  'FIgLib frames or detection cache not on disk',
);

let demo = null;
let output = '';

function waitForOutput(pattern, timeout = 60_000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`no "${pattern}" in:\n${output}`)), timeout);
    const check = () => {
      if (pattern.test(output)) {
        clearTimeout(timer);
        resolve();
      } else setTimeout(check, 100);
    };
    check();
  });
}

test.beforeAll(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  demo = spawn(
    PYTHON,
    [
      '-u',
      'scripts/frame_detection/demo_replay.py',
      '--sequence', SEQUENCE,
      '--cached',
      '--fps', '2',
      '--start-offset', '-300',
      '--after-alert', '2',
      '--port', String(API_PORT),
      '--evidence-port', String(API_PORT + 1),
      '--wait',
      '--log', path.join(REPO, 'data', 'interim', 'frame_detection', 'demo_e2e_run.json'),
    ], // prettier-ignore
    {
      cwd: REPO,
      env: {
        ...process.env,
        CORS_ORIGINS: 'http://127.0.0.1:5174',
        // throw-away accounts and audit log, never the default data/accounts.sqlite3
        ACCOUNTS_DATABASE_URL: `sqlite:///${path.join(REPO, 'data', 'interim', 'e2e_demo_accounts.sqlite3').replace(/\\/g, '/')}`,
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    },
  );
  demo.stdout.on('data', (d) => (output += d));
  demo.stderr.on('data', (d) => (output += d));
  await waitForOutput(/Press Enter to start the replay/);
});

test.afterAll(async () => {
  if (!demo) return;
  const exited = new Promise((r) => demo.once('exit', r));
  demo.kill();
  await exited;
});

test('the replayed sequence raises an alert that reaches the dashboard live', async ({ page }) => {
  // evidence frames are "<sequence>/<frame>.jpg": serve them from the preprocessed FIgLib
  await page.route('http://evidence.test/frames/**', (route) => {
    const parts = new URL(route.request().url()).pathname.split('/').slice(-2);
    const file = path.join(FRAMES, ...parts.map(decodeURIComponent));
    if (!fs.existsSync(file)) return route.fulfill({ status: 404 });
    return route.fulfill({ path: file, contentType: 'image/jpeg' });
  });
  await login(page);
  await expect(page.locator('.connection')).toHaveText('En direct');
  await expect(page.locator('.alert-card')).toHaveCount(0); // example alert removed
  await page.screenshot({ path: path.join(SHOTS, '08_demo_avant_alerte.png') });

  demo.stdin.write('\n'); // start the replay only now: the alert can only come by WebSocket
  await waitForOutput(/alert .* published, .* min after ignition/);
  const card = page.locator('.alert-card', { hasText: CAMERA });
  await expect(card).toBeVisible({ timeout: 15_000 });
  await expect(card).toContainText('En attente');
  await expect(card).toContainText('Nouvelle'); // arrived live: pulses on the map
  await expect(page.locator('.leaflet-tile-loaded').first()).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(1500); // end of the zoom animation to the uncertainty circle
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.screenshot({ path: path.join(SHOTS, '09_demo_alerte_recue.png') });
  await card.getByRole('link', { name: /Voir le détail/ }).click();
  await expect(page.locator('.evidence-frame')).toHaveCount(4);
  await expect(page.locator('.evidence-frame img').last()).toHaveJSProperty('complete', true);
  await expect(page.locator('.location')).toContainText('Position de la caméra seulement');
  await page.screenshot({ path: path.join(SHOTS, '10_demo_detail_alerte.png') });

  await waitForOutput(/Summary/);
  expect(output).toMatch(new RegExp(`${SEQUENCE}: 1\\.0 min`));
});
