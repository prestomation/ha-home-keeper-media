import json from '@rollup/plugin-json';
import terser from '@rollup/plugin-terser';
import typescript from '@rollup/plugin-typescript';
import virtual from '@rollup/plugin-virtual';
import { readFileSync } from 'fs';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';

// PANEL_VERSION in const.py is the source of the version (release.yml checks that it
// is the same as the manifest.json version). Both bundles show it.
const constPy = resolve(dirname(fileURLToPath(import.meta.url)), '../const.py');
let PANEL_VERSION = '0.0.0';
try {
  const match = readFileSync(constPy, 'utf8').match(/PANEL_VERSION\s*=\s*"([^"]+)"/);
  if (match) PANEL_VERSION = match[1];
  else console.warn('Warning: PANEL_VERSION not found in const.py, using 0.0.0');
} catch (err) {
  throw new Error(`Failed to read version from const.py: ${err.message}`);
}

const BUILD_DATE = new Date().toISOString().split('T')[0];

// Each bundle has the texts of each language and the version.
const plugins = () => [
  json({ compact: true }),
  typescript({ tsconfig: './tsconfig.json' }),
  virtual({ 'panel-version': `export const PANEL_VERSION = '${PANEL_VERSION}';` }),
  terser({ format: { comments: /^\**\n \* Home Keeper Media/ } }),
];

const banner = (what) =>
  `/**\n * Home Keeper Media ${what}.\n * Version: ${PANEL_VERSION}\n * Built: ${BUILD_DATE}\n */`;

// The integration serves `dist/` as a static path, so the sources, the tests and
// node_modules are not public. Each bundle is 1 file and an ES module.
const bundle = (name, entry, what) => ({
  input: { [name]: entry },
  output: { dir: 'dist', format: 'es', entryFileNames: '[name].js', banner: banner(what) },
  plugins: plugins(),
});

export default [
  bundle('media-tab', 'src/tab-index.ts', 'tab (module for the Home Keeper panel)'),
  bundle('media-card', 'src/card-index.ts', 'card (module for a dashboard)'),
];
