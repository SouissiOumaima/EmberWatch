// End-to-end check of the dashboard against the real backend (in-memory alerts).
// The backend is started and stopped by the test itself (it checks the reconnection), the
// frontend by Playwright. Uses the installed Chrome, so no browser download is needed.
// Run: npx playwright test   (screenshots go to ../data/interim/screenshots/, not in Git)
import { defineConfig } from '@playwright/test';

export const API_PORT = 8765;
export const WEB_PORT = 5174;

export default defineConfig({
  testDir: './e2e',
  timeout: 120_000,
  workers: 1,
  reporter: 'list',
  outputDir: '../data/interim/playwright-results',
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    channel: 'chrome',
    headless: true,
    viewport: { width: 1440, height: 900 },
  },
  webServer: {
    command: `npx vite --port ${WEB_PORT} --strictPort --host 127.0.0.1`,
    url: `http://127.0.0.1:${WEB_PORT}`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      VITE_USE_MOCKS: 'false',
      VITE_API_URL: `http://127.0.0.1:${API_PORT}`,
      VITE_EVIDENCE_BASE_URL: 'http://evidence.test/frames',
    },
  },
});
