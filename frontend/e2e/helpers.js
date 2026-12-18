// Shared steps of the browser tests.

// Log in with a demo account (docs/demo.md): the operator by default.
export async function login(page, username = 'operateur', password = 'emberwatch-operateur') {
  await page.goto('/connexion');
  await page.getByLabel('Identifiant').fill(username);
  await page.getByLabel('Mot de passe', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Se connecter' }).click();
  await page.waitForURL(/\/plateforme/);
}
