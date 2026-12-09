// Bundles each tests/*.test.mjs with the esbuild that ships with Vite, then runs them with node's built-in runner.
// Usage (from frontend/):  node tests/run-unit.mjs        No dependency is added; esbuild is already a dependency of Vite.
import { build } from 'esbuild';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import os from 'node:os';
import fs from 'node:fs';

const here = path.dirname(fileURLToPath(import.meta.url));
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cara-unit-'));
const outs = [];
for (const name of ['decisionRules.test.mjs', 'liveAdapters.test.mjs', 'voiceCommands.test.mjs']) {
  const out = path.join(dir, name);
  await build({ entryPoints: [path.join(here, name)], bundle: true, platform: 'node', format: 'esm', outfile: out, logLevel: 'error' });
  outs.push(out);
}
const r = spawnSync(process.execPath, ['--test', ...outs], { stdio: 'inherit' });
process.exit(r.status ?? 1);
