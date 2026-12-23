// Shared steps of the browser tests.
import { test as base } from '@playwright/test';

export { expect } from '@playwright/test';

// A plain light gray 256 x 256 PNG, served for every map tile.
const TILE = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAIAAADTED8xAAAB/0lEQVR42u3TMQ0AAAzDsPLHuaMwdg/DLBlBpKQdeCsSYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgAA6iAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAwABgADAAGAAOAAcAAYAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA2AAFTAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMAAYAA4ABwABgADAAGAAMgAHAAGAAMAAYAAwABgADgAHAAGAAMAAYAAwABgADgAHAAGAAMAAYAAwABgADgAHAAGAAMAAYAAwABgADgAHAAGAAMAAYAAwABgADgAHAAGAAMAAYAAwABgADwLXZECiNBJ0LmwAAAABJRU5ErkJggg==',
  'base64',
);

// Requests to anything but this machine and the fake evidence host.
const EXTERNAL = /^https?:\/\/(?!127\.0\.0\.1[:/]|localhost[:/]|evidence\.test\/)/;

// The tests do not depend on Internet: map tiles (ArcGIS basemaps of LiveMap.jsx) get the plain
// tile above, and any other external request is refused, so a new one makes a test fail here
// rather than depend on the network. A slow tile server once made the reconnection test time out.
// `target`: a page or a browser context (all its pages).
export async function offlineMap(target) {
  await target.route(EXTERNAL, (route) =>
    /\/tile\/\d+\/\d+\/\d+/.test(route.request().url())
      ? route.fulfill({ status: 200, contentType: 'image/png', body: TILE })
      : route.abort('internetdisconnected'),
  );
}

// `test` of Playwright, with the map offline in every page of the test's browser context.
export const test = base.extend({
  context: async ({ context }, use) => {
    await offlineMap(context);
    await use(context);
  },
});

// Log in with a demo account (docs/demo.md): the operator by default.
// The guided tour of the first login is turned off, except when a test asks for it.
export async function login(page, username = 'operateur', password = 'emberwatch-operateur', { tour = false } = {}) {
  if (!tour) {
    await page.addInitScript((u) => window.localStorage.setItem(`saher.tour.${u}`, '"off"'), username);
  }
  await page.goto('/connexion');
  await page.getByLabel('Identifiant').fill(username);
  await page.getByLabel('Mot de passe', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Se connecter' }).click();
  await page.waitForURL(/\/plateforme/);
}
