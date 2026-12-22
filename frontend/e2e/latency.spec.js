// Alert latency of the defence demo (specification: alert visible on the dashboard within 10 s).
// scripts/frame_detection/demo_replay.py replays the 3 demo sequences live (YOLO + SAHI + 2 of 5)
// and logs, for each alert, the wall clock at the end of the processing of the frame that fires
// it. The page records when the alert card is painted. Both clocks are the same machine's.
// Latency = display time - end of processing of the triggering frame.
// Results: ../data/interim/frame_detection/latency_e2e.json (not in Git).
// DEMO_CACHED=1 uses the cached detections instead of the GPU (same latency path after detection).
// Skipped when the FIgLib frames are not on disk (data are not in Git).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { API_PORT } from '../playwright.config.js';
import { expect, login, test } from './helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const FRAMES = path.join(REPO, 'data', 'interim', 'figlib_1040x1856');
const OUT = path.join(REPO, 'data', 'interim', 'frame_detection', 'latency_e2e.json');
const LOG = path.join(REPO, 'data', 'interim', 'frame_detection', 'demo_latency_run.json');
const PYTHON = process.env.PYTHON ?? 'python';
const LIMIT_MS = 10_000;
const SEQUENCES = {
  '20180718_FIRE_syp-w-mobo-c': 'syp-w-mobo-c',
  '20261015_HendersonFire_buff-s-mobo-c': 'buff-s-mobo-c',
  '20180728_FIRE_rm-w-mobo-c': 'rm-w-mobo-c',
};

test.skip(
  Object.keys(SEQUENCES).some((s) => !fs.existsSync(path.join(FRAMES, s))),
  'FIgLib demo sequences not on disk',
);
test.setTimeout(600_000);

let demo = null;
let output = '';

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

test.beforeAll(async () => {
  const cached = process.env.DEMO_CACHED === '1' ? ['--cached'] : [];
  demo = spawn(
    PYTHON,
    [
      '-u',
      'scripts/frame_detection/demo_replay.py',
      '--sequence', ...Object.keys(SEQUENCES),
      ...cached,
      '--fps', '1',
      '--start-offset', '-300',
      '--after-alert', '1',
      '--pause', '3',
      '--port', String(API_PORT),
      '--evidence-port', String(API_PORT + 1),
      '--wait',
      '--log', LOG,
    ], // prettier-ignore
    {
      cwd: REPO,
      env: {
        ...process.env,
        CORS_ORIGINS: 'http://127.0.0.1:5174',
        // throw-away accounts and audit log, never the default data/accounts.sqlite3
        ACCOUNTS_DATABASE_URL: `sqlite:///${path.join(REPO, 'data', 'interim', 'e2e_latency_accounts.sqlite3').replace(/\\/g, '/')}`,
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

test('each demo alert is shown on the dashboard within 10 s of its frame', async ({ page }) => {
  // record the paint time of the first card of each camera (wall clock, Unix ms)
  await page.addInitScript((cameras) => {
    window.__shown = {};
    const seen = () => {
      for (const card of document.querySelectorAll('.alert-card')) {
        for (const camera of cameras) {
          if (!window.__shown[camera] && card.textContent.includes(camera)) {
            window.__shown[camera] = -1; // pending paint
            requestAnimationFrame(() => {
              window.__shown[camera] = performance.timeOrigin + performance.now();
            });
          }
        }
      }
    };
    new MutationObserver(seen).observe(document, { childList: true, subtree: true });
  }, Object.values(SEQUENCES));

  await login(page);
  await expect(page.locator('.connection')).toHaveText('En direct');
  await expect(page.locator('.alert-card')).toHaveCount(0);

  demo.stdin.write('\n');
  await waitForOutput(/Written: /);
  for (const camera of Object.values(SEQUENCES)) {
    await expect(page.locator('.alert-card', { hasText: camera })).toBeVisible({ timeout: 15_000 });
  }
  await page.waitForFunction(
    (cameras) => cameras.every((c) => window.__shown[c] > 0),
    Object.values(SEQUENCES),
  );
  const shown = await page.evaluate(() => window.__shown);
  const log = JSON.parse(fs.readFileSync(LOG, 'utf-8'));

  const rows = log.runs.map((run) => {
    const camera = SEQUENCES[run.sequence_id];
    return {
      sequence_id: run.sequence_id,
      alert_id: run.alert_id,
      processed_at_ms: run.processed_at_ms,
      published_at_ms: run.published_at_ms,
      displayed_at_ms: Math.round(shown[camera]),
      latency_ms: Math.round(shown[camera]) - run.processed_at_ms,
      publish_ms: run.published_at_ms - run.processed_at_ms,
    };
  });
  const latencies = rows.map((r) => r.latency_ms);
  fs.writeFileSync(
    OUT,
    `${JSON.stringify(
      {
        source: log.source,
        definition:
          'display time of the alert card (first paint, browser) - end of processing of the ' +
          'frame that fires the alert (demo_replay.py); same machine clock',
        limit_ms: LIMIT_MS,
        max_latency_ms: Math.max(...latencies),
        runs: rows,
      },
      null,
      2,
    )}\n`,
  );
  for (const r of rows) {
    expect(r.latency_ms).toBeGreaterThanOrEqual(0);
    expect(r.latency_ms).toBeLessThan(LIMIT_MS);
  }
});
