import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

const FRONTEND = 'custom_components/home_keeper_media/frontend';

export default defineConfig({
  resolve: {
    alias: {
      // Rollup makes `panel-version` a virtual module. The tests use a stub.
      'panel-version': fileURLToPath(new URL(`./${FRONTEND}/test/panel-version-stub.js`, import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    // More inputs (see test/fast-check-setup.js) need more time.
    testTimeout: 5000 * Number(process.env.HKM_FC_RUNS || 1),
    setupFiles: [`${FRONTEND}/test/fast-check-setup.js`],
    // The frontend tests, and the tests of the docs site scripts (website/scripts/).
    include: [`${FRONTEND}/test/**/*.test.js`, 'tests/frontend/**/*.test.js'],
  },
});
