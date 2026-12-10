import { configDefaults, defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
  },
  test: {
    // e2e/ holds the Playwright tests (npx playwright test), not unit tests
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
});
