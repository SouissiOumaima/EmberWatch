import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { API_PORT } from '../playwright.config.js';
import { expect, login, test } from './helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const SHOTS = path.join(REPO, 'data', 'interim', 'screenshots');
const FRAMES = path.join(REPO, 'data', 'interim', 'figlib_1040x1856');
const API = `http://127.0.0.1:${API_PORT}`;
const PYTHON = process.env.PYTHON ?? 'python';
const ALERT_ID = '5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51'; // contracts/examples/alert.json

let backend = null;

async function waitForMapTiles(page) {
  await expect(page.locator('.leaflet-tile-loaded').first()).toBeVisible({ timeout: 20_000 });
  await page.waitForLoadState('networkidle').catch(() => {});
}

async function startBackend() {
  backend = spawn(
    PYTHON,
    ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT)],
    {
      cwd: REPO,
      env: {
        ...process.env,
        ALERTS_BACKEND: 'memory',
        // throw-away accounts and audit log, not the demo database
        ACCOUNTS_DATABASE_URL: `sqlite:///${path.join(REPO, 'data', 'interim', 'e2e_dashboard_accounts.sqlite3').replace(/\\/g, '/')}`,
        EMBERWATCH_BCRYPT_ROUNDS: '4',
        EMBERWATCH_REQUIRE_LOGIN: '1', // as in the demo: alerts read and decided after login
        CORS_ORIGINS: 'http://127.0.0.1:5174',
        PYTHONPATH: `${path.join(REPO, 'src')}${path.delimiter}${REPO}`,
      },
      stdio: 'ignore',
    },
  );
  for (let i = 0; i < 120; i += 1) {
    try {
      if ((await fetch(`${API}/health`)).ok) return;
    } catch {
      // not up yet
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('backend did not start');
}

async function stopBackend() {
  if (!backend) return;
  const exited = new Promise((r) => backend.once('exit', r));
  backend.kill();
  await exited;
  backend = null;
}

// Four consecutive frames of a FIgLib sequence on disk, from ignition on (offset >= 0), to
// stand in for the evidence frames t-3min .. t0 of the example alert.
function evidenceFrames() {
  if (!fs.existsSync(FRAMES)) return [];
  for (const seq of fs.readdirSync(FRAMES).sort()) {
    const dir = path.join(FRAMES, seq);
    if (!fs.statSync(dir).isDirectory()) continue;
    const after = fs
      .readdirSync(dir)
      .filter((f) => /_\+?\d+\.jpg$/.test(f) && !f.includes('_-'))
      .sort();
    if (after.length >= 6) return after.slice(2, 6).map((f) => path.join(dir, f));
  }
  return [];
}

// Output of Oumaima's locate() (I2, current stub) for a real I5 camera, computed by her code.
function locateStub(cameraId) {
  const code = [
    'import json',
    'from backend.app.alerts.cameras import load_cameras',
    'from emberwatch.common.contracts import Box',
    'from emberwatch.geolocation import locate',
    `camera = load_cameras()["${cameraId}"]`,
    'box = Box(x1=900, y1=500, x2=1000, y2=560)',
    'print(locate(box, camera).model_dump_json())',
  ].join('\n');
  const out = spawnSync(PYTHON, ['-c', code], {
    cwd: REPO,
    env: { ...process.env, PYTHONPATH: `${path.join(REPO, 'src')}${path.delimiter}${REPO}` },
    encoding: 'utf-8',
  });
  if (out.status !== 0) throw new Error(out.stderr);
  return JSON.parse(out.stdout);
}

test.beforeAll(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  await startBackend();
});

test.afterAll(async () => {
  await stopBackend();
});

test.beforeEach(async ({ page }) => {
  const frames = evidenceFrames();
  await page.route('http://evidence.test/frames/**', (route) => {
    const name = decodeURIComponent(route.request().url().split('/').pop());
    const index = ['t-3min.jpg', 't-2min.jpg', 't-1min.jpg', 't0.jpg'].indexOf(name);
    if (index < 0 || !frames[index]) return route.fulfill({ status: 404 });
    return route.fulfill({ path: frames[index], contentType: 'image/jpeg' });
  });
  await login(page);
});

test('an alert is shown with its evidence frames and its position uncertainty', async ({
  page,
}) => {
  const card = page.locator('.alert-card').first();
  await expect(card).toContainText('CAM-03');
  await expect(card).toContainText('92 %');
  await expect(page.locator('.connection')).toHaveText('En direct');
  await waitForMapTiles(page);
  await page.screenshot({ path: path.join(SHOTS, '01_tableau_de_bord.png') });
  await card.getByRole('link', { name: /Voir le détail/ }).click();
  await expect(page.locator('.evidence-frame')).toHaveCount(4);
  await expect(page.locator('.location')).toContainText('± 850 m');
  await expect(page.locator('.location')).toContainText('Rayon de visée sur le relief');
  await expect(page.locator('.summary')).toContainText('caméra CAM-03');
  if (evidenceFrames().length === 4) {
    await expect(page.locator('.evidence-frame img').first()).toHaveJSProperty('complete', true);
  }
  await page.screenshot({ path: path.join(SHOTS, '02_detail_alerte.png') });
});

test('without Internet the map says so and the alert stays usable', async ({ page }) => {
  // basemap tiles fail from now on (page routes win over the context's simulated tiles)
  await page.route(/\/tile\/\d+\/\d+\/\d+/, (route) => route.abort('internetdisconnected'));
  await page.locator('.alert-card', { hasText: 'CAM-03' }).getByRole('link', { name: /Voir le détail/ }).click();
  await expect(page.locator('.map-offline')).toContainText("pas d'accès à Internet");
  await expect(page.locator('.evidence-frame')).toHaveCount(4);
  await expect(page.getByRole('button', { name: /Confirmer/ })).toBeEnabled();
});

test('the output of locate() (camera position) is shown as a coarse position', async ({
  page,
}) => {
  const location = locateStub('lo-s-mobo-c'); // orientation_uncertain: 2 x 10 km
  expect(location.method).toBe('CAMERA_POSITION');
  const stubId = '0f7d1c2b-3a4e-4f5a-8b6c-7d8e9f0a1b2c';
  await page.route(`${API}/alerts`, async (route) => {
    const alerts = await (await route.fetch()).json();
    const stub = {
      ...alerts[0],
      alert_id: stubId,
      camera_id: 'lo-s-mobo-c',
      location,
      bearing_deg: null,
      elevation_deg: null,
    };
    return route.fulfill({ json: [stub, ...alerts] });
  });
  await page.goto(`/plateforme/alertes/${stubId}`);
  const where = page.locator('.location');
  await expect(where).toHaveClass(/location-coarse/);
  await expect(where).toContainText('± 20 km');
  await expect(where).toContainText('Position de la caméra seulement');
  await expect(page.getByText('Position grossière, à ne pas prendre pour celle du feu', { exact: false })).toBeVisible();
  await expect(page.locator('.summary')).toContainText('celle de la caméra, à ± 20 km');
  await page.screenshot({ path: path.join(SHOTS, '03_position_grossiere.png') });
});

test('dismissing an alert requires a reason, which reaches the backend', async ({ page }) => {
  await page.goto(`/plateforme/alertes/${ALERT_ID}`);
  await page.getByRole('button', { name: /Rejeter…/ }).click();
  const submit = page.getByRole('button', { name: "Rejeter l'alerte" });
  await expect(submit).toBeDisabled();
  const options = await page.locator('select#reason option').allTextContents();
  expect(options).toHaveLength(10); // placeholder + the 9 M4 codes
  await page.screenshot({ path: path.join(SHOTS, '04_rejet_motif_obligatoire.png') });

  await page.locator('select#reason').selectOption('fog_low_cloud');
  await page.getByLabel("Note de l'opérateur (facultative)").fill('low cloud on the ridge');
  await expect(submit).toBeEnabled();
  const decision = page.waitForRequest((r) => r.url().endsWith(`/alerts/${ALERT_ID}/decision`));
  await submit.click();
  const body = (await decision).postDataJSON();
  expect(body).toEqual({
    decision: 'DISMISS',
    reason_code: 'fog_low_cloud',
    reason: 'low cloud on the ridge',
    operator: 'operateur',
  });
  await expect(page.locator('h1 .badge')).toHaveText('Rejetée');
  // the API needs a session to read alerts (EMBERWATCH_REQUIRE_LOGIN=1, as in the demo)
  expect((await fetch(`${API}/alerts/${ALERT_ID}`)).status).toBe(401);
  const session = await (
    await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: 'operateur', password: 'emberwatch-operateur' }),
    })
  ).json();
  const stored = await (
    await fetch(`${API}/alerts/${ALERT_ID}`, { headers: { Authorization: `Bearer ${session.token}` } })
  ).json();
  expect(stored.status).toBe('DISMISSED');
  // the audit trail shows who decided, and why
  await expect(page.getByText('Alerte rejetée : Brouillard / nuage bas')).toBeVisible();
  await expect(page.getByText(/par operateur/)).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS, '05_alerte_rejetee.png') });
});

test('the live indicator shows the reconnection when the backend stops and restarts', async ({
  page,
}) => {
  const status = page.locator('.connection');
  await expect(status).toHaveText('En direct');
  await waitForMapTiles(page); // initial requests done before the backend goes away
  await stopBackend();
  await expect(status).toContainText('Reconnexion', { timeout: 15_000 });
  await page.screenshot({ path: path.join(SHOTS, '06_reconnexion.png') });
  await startBackend();
  // the restarted API forgot the session (kept in memory): no page stuck on « erreur 401 », the
  // operator is sent to the sign-in page with the reason, then finds the dashboard again
  await expect(page.getByText(/Votre session a pris fin/)).toBeVisible({ timeout: 40_000 });
  await expect(page).toHaveURL(/\/connexion/);
  await page.screenshot({ path: path.join(SHOTS, '07a_session_terminee.png') });
  await login(page);
  await expect(status).toHaveText('En direct', { timeout: 40_000 });
  // the restarted in-memory backend has the example alert pending again: the list is reloaded
  // and the error of the outage is gone
  await expect(page.locator('.alert-card', { hasText: 'CAM-03' })).toContainText('En attente');
  await expect(page.getByText(/erreur 401/)).toHaveCount(0);
  await expect(page.getByText(/ne répond pas/)).toHaveCount(0);
  await waitForMapTiles(page);
  await page.screenshot({ path: path.join(SHOTS, '07_retour_en_direct.png') });
});
