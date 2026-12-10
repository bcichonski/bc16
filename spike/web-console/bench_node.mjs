// Spike (#263): the same session as the page, under Pyodide in Node (V8, no worker).
//
//   ./fetch_pyodide.sh && python3 package.py
//   TZ=Europe/Warsaw node bench_node.mjs [--json results/node.json]
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import os from 'node:os';
import { runSpikeSession } from './session.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const jsonArg = process.argv.indexOf('--json');
const jsonPath = jsonArg > 0 ? process.argv[jsonArg + 1] : null;

const t0 = performance.now();
const { loadPyodide } = await import(path.join(HERE, 'pyodide', 'pyodide.mjs'));
const pyodide = await loadPyodide({ indexURL: path.join(HERE, 'pyodide') + path.sep });
const loadMs = performance.now() - t0;

const io = {
  fetchBytes: async (p) => new Uint8Array(await readFile(path.join(HERE, p))),
  now: () => performance.now(),
  log: (m) => console.error(m),
};
const result = await runSpikeSession(pyodide, io,
  { engine: `Node ${process.version} (V8 ${process.versions.v8})`, loadMs });
result.machine = { nproc: os.cpus().length, cpu: os.cpus()[0]?.model, loadavg: os.loadavg(),
                   platform: `${os.platform()} ${os.release()}`, TZ_env: process.env.TZ ?? null };
const text = JSON.stringify(result, null, 2);
console.log(text);
console.log('EQUALITY', result.equality.pass && result.equality.all_runs_same ? 'PASS'
  : `FAIL first difference at byte ${result.equality.first_difference}`);
if (jsonPath) {
  await mkdir(path.dirname(path.resolve(jsonPath)), { recursive: true });
  await writeFile(jsonPath, text + '\n');
}
process.exit(result.equality.pass ? 0 : 1);
