// Video of the defence demo (deliverable: 3 to 5 min), recorded by Playwright.
// Path: replayed FIgLib sequence -> alert received live -> evidence and position uncertainty ->
// dismissal with an M4 reason -> reconnection after the backend restarts.
// The replay panel at the bottom right is an overlay injected by this test (current frame and
// score from demo_replay.py's output), not part of the dashboard.
// Only runs on demand: RECORD_VIDEO=1 npx playwright test e2e/demo_video.spec.js
// Output: ../data/interim/video/demo_emberwatch.webm (not in Git).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';
import { API_PORT } from '../playwright.config.js';
import { login } from './helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const FRAMES = path.join(REPO, 'data', 'interim', 'figlib_1040x1856');
const VIDEO_DIR = path.join(REPO, 'data', 'interim', 'video');
const PYTHON = process.env.PYTHON ?? 'python';
const FIRST = ['20180718_FIRE_syp-w-mobo-c', 'syp-w-mobo-c'];
const SECOND = ['20180728_FIRE_rm-w-mobo-c', 'rm-w-mobo-c'];
const FPS = process.env.DEMO_FPS ?? '0.4';

test.skip(process.env.RECORD_VIDEO !== '1', 'video only on demand (RECORD_VIDEO=1)');
test.skip(
  [FIRST[0], SECOND[0]].some((s) => !fs.existsSync(path.join(FRAMES, s))),
  'FIgLib demo sequences not on disk',
);
test.setTimeout(900_000);
test.use({ video: { mode: 'on', size: { width: 1440, height: 900 } } });

let demo = null;
let output = '';

function startDemo(sequence, wait) {
  output = '';
  const cached = process.env.DEMO_CACHED === '1' ? ['--cached'] : [];
  demo = spawn(
    PYTHON,
    [
      '-u',
      'scripts/frame_detection/demo_replay.py',
      '--sequence', sequence,
      ...cached,
      '--fps', FPS,
      '--start-offset', '-600',
      '--after-alert', '2',
      '--port', String(API_PORT),
      '--evidence-port', String(API_PORT + 1),
      ...(wait ? ['--wait'] : []),
      '--log', path.join(REPO, 'data', 'interim', 'frame_detection', 'demo_video_run.json'),
    ], // prettier-ignore
    {
      cwd: REPO,
      env: {
        ...process.env,
        CORS_ORIGINS: 'http://127.0.0.1:5174',
        // throw-away accounts and audit log, never the default data/accounts.sqlite3
        ACCOUNTS_DATABASE_URL: `sqlite:///${path.join(REPO, 'data', 'interim', 'e2e_demo_video_accounts.sqlite3').replace(/\\/g, '/')}`,
      },
      stdio: ['pipe', 'pipe', 'pipe'],
    },
  );
  demo.stdout.on('data', (d) => (output += d));
  demo.stderr.on('data', (d) => (output += d));
}

async function stopDemo() {
  if (!demo || demo.exitCode !== null) return;
  const exited = new Promise((r) => demo.once('exit', r));
  demo.kill();
  await exited;
}

function waitForOutput(pattern, timeout = 300_000) {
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

// Overlay of the replay: follows the "t=... score=... hits=..." lines of demo_replay.py
function followReplay(page, sequence) {
  let done = 0;
  const timer = setInterval(async () => {
    const lines = output.split('\n').filter((l) => /^\s+t=/.test(l));
    if (lines.length === done) return;
    done = lines.length;
    const line = lines.at(-1);
    const m = line.match(/t=\s*([+-]?[\d.]+) min\s+score=([\d.]+)\s+hits=(\d+)\/(\d+)\s*(ALERT)?/);
    if (!m) return;
    const offset = Math.round(Number(m[1]) * 60);
    const name = `_${offset < 0 ? '-' : '+'}${String(Math.abs(offset)).padStart(5, '0')}.jpg`;
    const file = fs.readdirSync(path.join(FRAMES, sequence)).find((f) => f.endsWith(name));
    const caption =
      `Replay ${sequence} - t = ${m[1]} min from ignition - score ${m[2]} - ` +
      `${m[3]}/${m[4]} frames over threshold${m[5] ? ' - ALERT' : ''}`;
    await page
      .evaluate(
        ([src, text]) => {
          let box = document.getElementById('replay-overlay');
          if (!box) {
            box = document.createElement('div');
            box.id = 'replay-overlay';
            box.style.cssText =
              // bottom right, over the camera wall: the alert card and the map stay visible
              'position:fixed;bottom:12px;right:12px;width:420px;z-index:10000;background:#111;' +
              'color:#fff;font:13px sans-serif;padding:6px;border-radius:6px;opacity:.92;' +
              'pointer-events:none'; // display only: must not catch the hovers of the test
            box.innerHTML = '<img style="width:100%;display:block"><div></div>';
            document.body.appendChild(box);
          }
          if (src) box.querySelector('img').src = src;
          box.querySelector('div').textContent = text;
        },
        [file ? `http://evidence.test/frames/${sequence}/${file}` : null, caption],
      )
      .catch(() => {});
  }, 200);
  return () => clearInterval(timer);
}

test.afterAll(stopDemo);

test('demo video: replay, live alert, evidence, M4 dismissal, reconnection', async ({ page }) => {
  await page.route('http://evidence.test/frames/**', (route) => {
    const parts = new URL(route.request().url()).pathname.split('/').slice(-2);
    const file = path.join(FRAMES, ...parts.map(decodeURIComponent));
    if (!fs.existsSync(file)) return route.fulfill({ status: 404 });
    return route.fulfill({ path: file, contentType: 'image/jpeg' });
  });

  // 1. empty dashboard, live connection
  startDemo(FIRST[0], true);
  await waitForOutput(/Press Enter to start the replay/);
  await login(page);
  await expect(page.locator('.connection')).toHaveText('En direct');
  await expect(page.locator('.leaflet-tile-loaded').first()).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(8_000);

  // 2. replayed sequence -> alert received live
  const stopFollow = followReplay(page, FIRST[0]);
  demo.stdin.write('\n');
  const card = page.locator('.alert-card', { hasText: FIRST[1] });
  await expect(card).toBeVisible({ timeout: 300_000 });
  await waitForOutput(/Written: /);
  stopFollow();
  await page.waitForTimeout(6_000);

  // 3. alert detail: rule-based summary, evidence time-lapse with the box, position
  await card.getByRole('link', { name: /Voir le détail/ }).click();
  await expect(page.locator('.evidence-frame')).toHaveCount(4);
  await page.waitForTimeout(10_000);
  await page.locator('.location').scrollIntoViewIfNeeded();
  await page.locator('.location').hover();
  await page.waitForTimeout(6_000);

  // 4. dismissal with an M4 reason and a note
  await page.getByRole('button', { name: /Rejeter…/ }).click();
  await page.waitForTimeout(3_000);
  await page.locator('select#reason').selectOption('fog_low_cloud');
  await page.waitForTimeout(2_000);
  await page
    .getByLabel("Note de l'opérateur (facultative)")
    .pressSequentially('nuage bas sur la crête', { delay: 80 });
  await page.waitForTimeout(2_000);
  await page.getByRole('button', { name: "Rejeter l'alerte" }).click();
  await expect(page.locator('h1 .badge')).toHaveText('Rejetée');
  await page.waitForTimeout(6_000);
  await page.getByRole('link', { name: 'Tableau de bord' }).first().click();
  await page.waitForTimeout(4_000);

  // 5. the backend stops: reconnection, then back to live with a new replay
  await stopDemo();
  const status = page.locator('.connection');
  await expect(status).toContainText('Reconnexion', { timeout: 15_000 });
  await page.waitForTimeout(8_000);
  startDemo(SECOND[0], true);
  await waitForOutput(/Press Enter to start the replay/);
  await expect(status).toHaveText('En direct', { timeout: 60_000 });
  await page.waitForTimeout(5_000);
  const stopFollow2 = followReplay(page, SECOND[0]);
  demo.stdin.write('\n');
  await expect(page.locator('.alert-card', { hasText: SECOND[1] })).toBeVisible({
    timeout: 300_000,
  });
  await waitForOutput(/Written: /);
  stopFollow2();
  await page.waitForTimeout(10_000);

  const video = page.video();
  await page.close();
  fs.mkdirSync(VIDEO_DIR, { recursive: true });
  await video.saveAs(path.join(VIDEO_DIR, 'demo_emberwatch.webm'));
});
