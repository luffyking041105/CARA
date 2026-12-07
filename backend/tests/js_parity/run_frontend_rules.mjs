// Runs the FRONTEND decision rules and ERS formula on a list of cases, for the Python parity test.
// Usage: node run_frontend_rules.mjs <cases.json>   -> prints a JSON array of results.
// The frontend imports modules without the ".js" extension (bundler style); the hook below adds it for Node.
import { registerHooks } from 'node:module';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

registerHooks({
  resolve(specifier, context, nextResolve) {
    try {
      return nextResolve(specifier, context);
    } catch (err) {
      if (specifier.startsWith('.') && !path.extname(specifier)) return nextResolve(`${specifier}.js`, context);
      throw err;
    }
  },
});

const root = path.resolve(import.meta.dirname, '../../..');
const fe = (p) => pathToFileURL(path.join(root, 'frontend', 'src', p)).href;
const { evaluateDecision } = await import(fe('utils/decisionRules.js'));
const { computeErs } = await import(fe('data/environmentPresets.js'));

const cases = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const out = cases.map((c) => {
  const env = computeErs(c.env);
  const d = evaluateDecision({ components: c.components, driverState: c.driverState, ers: env.ersExact });
  return { ersExact: env.ersExact, ers: env.ers, vhsExact: d.vhsExact, priority: d.priority, because: d.because };
});
process.stdout.write(JSON.stringify(out));
