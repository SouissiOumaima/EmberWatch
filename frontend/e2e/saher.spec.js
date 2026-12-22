// Saher features against the real backend: guided tour, profile, field mission updated live,
// admin pages and the phone drawer. Accounts go to a throw-away database (not the demo one).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';
import { API_PORT } from '../playwright.config.js';
import { login } from './helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const TMP = path.join(REPO, 'data', 'interim', 'e2e_saher');
const API = `http://127.0.0.1:${API_PORT}`;
const PYTHON = process.env.PYTHON ?? 'python';
const ALERT_ID = '5c2e8f4a-1b7d-4c3e-9a26-3f0d8e7b6a51'; // contracts/examples/alert.json

let backend = null;

test.beforeAll(async () => {
  fs.rmSync(TMP, { recursive: true, force: true });
  fs.mkdirSync(TMP, { recursive: true });
  backend = spawn(
    PYTHON,
    ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT)],
    {
      cwd: REPO,
      env: {
        ...process.env,
        ALERTS_BACKEND: 'memory',
        ACCOUNTS_DATABASE_URL: `sqlite:///${path.join(TMP, 'accounts.sqlite3').replace(/\\/g, '/')}`,
        PROFILE_PHOTOS_DIR: path.join(TMP, 'photos'),
        EMBERWATCH_BCRYPT_ROUNDS: '4',
        EMBERWATCH_REQUIRE_LOGIN: '1', // as in the demo: alerts read and decided after login
        CORS_ORIGINS: 'http://127.0.0.1:5174',
        WORKER_STATUS_FILE: path.join(TMP, 'worker_status.json'),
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
});

test.afterAll(async () => {
  if (!backend) return;
  const exited = new Promise((r) => backend.once('exit', r));
  backend.kill();
  await exited;
});

test('the guided tour opens at the first login and can be turned off', async ({ page }) => {
  await login(page, 'admin', 'emberwatch-admin', { tour: true });
  const bubble = page.getByRole('dialog', { name: 'Tableau de bord' });
  await expect(bubble).toBeVisible({ timeout: 10_000 });
  await bubble.getByRole('button', { name: 'Suivant' }).click();
  await expect(page.getByRole('dialog', { name: 'Carte' })).toBeVisible();
  await page.getByRole('button', { name: 'Fermer la visite' }).click();
  await expect(page.locator('.tour')).toHaveCount(0);
  await page.reload();
  await page.waitForTimeout(2000);
  await expect(page.locator('.tour')).toHaveCount(0); // « ne plus afficher » was ticked
});

test('the profile keeps the phone and organisation', async ({ page }) => {
  await login(page);
  await page.getByTitle('Mon profil').click();
  await expect(page.getByRole('heading', { name: 'Mon profil' })).toBeVisible();
  await page.getByLabel('Téléphone').fill('+216 71 000 000');
  await page.getByLabel('Organisation').fill('Protection civile');
  await page.getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.getByText('Profil enregistré')).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Organisation')).toHaveValue('Protection civile');
});

test('a field mission moves live from the phone page to the control room', async ({ page, context }) => {
  await login(page);
  await page.goto(`/plateforme/alertes/${ALERT_ID}`);
  await page.getByRole('button', { name: /Confirmer/ }).click();
  await page.getByRole('button', { name: /Envoyer une équipe/ }).click();
  const link = page.locator('.mission-url');
  await expect(page.getByRole('img', { name: 'QR code du lien de mission' })).toBeVisible();
  const url = await link.textContent();
  await page.getByRole('button', { name: 'Fermer', exact: true }).click();

  const phone = await context.newPage();
  await phone.setViewportSize({ width: 375, height: 760 });
  await phone.goto(url);
  await expect(phone.getByRole('heading', { name: 'Mission créée' })).toBeVisible();
  await expect(phone.getByRole('link', { name: /Itinéraire/ })).toHaveAttribute('href', /google\.com\/maps\/dir/);
  await phone.getByLabel("Nom de l'équipe").fill('Équipe test');
  await phone.getByRole('button', { name: 'En route' }).click();
  await expect(phone.getByRole('heading', { name: 'Équipe en route' })).toBeVisible();

  await expect(page.getByText('Mission terrain : équipe en route')).toBeVisible({ timeout: 10_000 });
  await page.goto('/plateforme/missions');
  await expect(page.getByText('Équipe test')).toBeVisible();
  expect((await fetch(`${API}/field/inconnu`)).status).toBe(404);
});

test('admin pages show real data or an honest empty state', async ({ page }) => {
  await login(page, 'admin', 'emberwatch-admin');
  await page.goto('/plateforme/journal');
  await expect(page.getByRole('cell', { name: 'connexion' }).first()).toBeVisible();
  await page.goto('/plateforme/sante');
  await expect(page.getByText('Clients WebSocket')).toBeVisible();
  await expect(page.getByText('99 à 305 ms')).toBeVisible();
  const worker = page.getByTestId('worker-status');
  await expect(worker.getByText(/Fichier d.état absent/)).toBeVisible();
  // Test fixture in the format written by the worker's --status-file (PR #38).
  fs.writeFileSync(
    path.join(TMP, 'worker_status.json'),
    JSON.stringify({
      'syp-w-mobo-c': {
        mode: 'degraded',
        reason: 'dark',
        message: 'frame too dark (night): detection suspended',
        since: '2018-07-18T03:00:00+00:00',
      },
    }),
  );
  await page.reload();
  await expect(worker.getByText('1 caméra en mode dégradé.')).toBeVisible();
  await expect(worker.getByRole('cell', { name: 'syp-w-mobo-c' })).toBeVisible();
  await expect(worker.getByText(/trop sombre/)).toBeVisible();
  await page.screenshot({ path: path.join(REPO, 'data', 'interim', 'screenshots', 'saher_sante_worker.png'), fullPage: true });
  await page.goto('/plateforme/labo-seuil');
  await expect(page.getByRole('heading', { name: 'Labo du seuil' })).toBeVisible();
  const hasCurve = fs.existsSync(
    path.join(REPO, 'data', 'processed', 'frame_detection', 'figlib_delay_fa_curve_2of5.csv'),
  );
  await expect(page.getByText(hasCurve ? 'Fausses alarmes par caméra et par jour' : 'Pas de courbe à afficher')).toBeVisible();
  await page.goto('/plateforme/couverture');
  await expect(page.getByText(/du rectangle englobant/)).toBeVisible();
});

test('on a phone the menu is a drawer', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 });
  await login(page);
  const menu = page.getByRole('navigation', { name: 'Navigation principale' });
  await expect(menu).toBeHidden();
  await page.getByRole('button', { name: 'Ouvrir le menu' }).click();
  await expect(menu).toBeVisible();
  await menu.getByRole('link', { name: 'Alertes' }).click();
  await expect(page).toHaveURL(/\/plateforme\/alertes$/);
  await expect(menu).toBeHidden();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(375);
});
