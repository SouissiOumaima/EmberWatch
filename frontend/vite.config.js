import { configDefaults, defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // the Tunisia page shows member 3's figures from docs/rapport/figures (outside frontend/)
    fs: { allow: ['..'] },
    // evidence frames through the dev server, so a phone needs no extra open port
    // (VITE_EVIDENCE_BASE_URL=/__evidence; EVIDENCE_PROXY_TARGET defaults to the demo frame server)
    proxy: {
      '/__evidence': {
        target: process.env.EVIDENCE_PROXY_TARGET ?? 'http://127.0.0.1:8001',
        rewrite: (path) => path.replace(/^\/__evidence/, ''),
      },
    },
  },
  test: {
    // e2e/ holds the Playwright tests (npx playwright test), not unit tests
    exclude: [...configDefaults.exclude, 'e2e/**'],
  },
});
