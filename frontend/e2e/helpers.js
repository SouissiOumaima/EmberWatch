// Shared steps of the browser tests.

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
