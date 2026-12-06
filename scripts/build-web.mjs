import { build } from 'esbuild';
import { copyFile, cp, mkdir, readdir, rm } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';

const require = createRequire(import.meta.url);
const vision = dirname(require.resolve('@mediapipe/tasks-vision'));
const wasm = join(vision, 'wasm');

await rm(new URL('../dist/', import.meta.url), { recursive: true, force: true });
await mkdir('dist/wasm', { recursive: true });
const wasmFiles = (await readdir(wasm)).filter((file) => !file.includes('_module_'));
await Promise.all([
  build({ entryPoints: ['web/app.js'], bundle: true, minify: true, format: 'esm', outfile: 'dist/app.js' }),
  // MediaPipe loads its WASM glue with importScripts in a classic worker.
  build({ entryPoints: ['web/tracking-worker.js'], bundle: true, minify: true, format: 'iife', outfile: 'dist/tracking-worker.js' }),
  cp('web/assets', 'dist/assets', { recursive: true }),
  copyFile('web/index.html', 'dist/index.html'),
  copyFile('web/styles.css', 'dist/styles.css'),
  copyFile('models/hand_landmarker.task', 'dist/hand_landmarker.task'),
  ...wasmFiles.map((file) => copyFile(join(wasm, file), join('dist/wasm', file))),
]);
