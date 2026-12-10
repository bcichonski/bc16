// Spike (#263): open index.html in Playwright Chromium (headless shell) with the Europe/Warsaw
// time zone (override: SPIKE_TZ=Area/City), through `python3 -m http.server` started here, and collect the result.
//
//   ./fetch_pyodide.sh && python3 package.py
//   PLAYWRIGHT_BROWSERS_PATH=/ms-playwright node run_chromium.mjs [--json results/chromium.json]
// Playwright is taken from ./node_modules or, failing that, from the global npm folder.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { writeFile, mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const jsonArg = process.argv.indexOf('--json');
const jsonPath = jsonArg > 0 ? process.argv[jsonArg + 1] : null;

function loadPlaywright() {
  for (const name of ['playwright', 'playwright-core',
    '/usr/local/share/npm-global/lib/node_modules/playwright']) {
    try { return require(name); } catch { /* next */ }
  }
  throw new Error('playwright not found: npm install playwright-core in this folder');
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => { const { port } = srv.address(); srv.close(() => resolve(port)); });
    srv.on('error', reject);
  });
}

async function waitForServer(url, ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { const r = await fetch(url); if (r.ok) return; } catch { /* not yet */ }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`server did not start: ${url}`);
}

const { chromium } = loadPlaywright();
const port = await freePort();
const server = spawn('python3', ['-m', 'http.server', String(port), '--bind', '127.0.0.1'],
  { cwd: HERE, stdio: 'ignore' });
let browser;
let code = 1;
try {
  const base = `http://127.0.0.1:${port}/`;
  await waitForServer(base + 'index.html', 10000);
  browser = await chromium.launch({ headless: true });
  const timezoneId = process.env.SPIKE_TZ || 'Europe/Warsaw';
  const context = await browser.newContext({ timezoneId });
  const page = await context.newPage();
  page.on('pageerror', (e) => console.error('pageerror:', e));
  page.on('console', (m) => console.error('console:', m.text()));
  page.on('worker', (w) => w.on('console', (m) => console.error('worker console:', m.text())));
  await page.goto(base + 'index.html?auto');
  const timeoutMs = Number(process.env.SPIKE_TIMEOUT_MS || 600000);
  const end = Date.now() + timeoutMs;
  let done = false;
  while (!done) {
    if (Date.now() > end) throw new Error('timed out; status: ' + await page.textContent('#status'));
    done = await page.evaluate(() => Boolean(window.spikeResult || window.spikeError));
    if (!done) {
      console.error('status:', await page.textContent('#status'));
      await new Promise((r) => setTimeout(r, 5000));
    }
  }
  const err = await page.evaluate(() => window.spikeError);
  if (err) throw new Error('page error: ' + err);
  const result = await page.evaluate(() => window.spikeResult);
  result.engine = `Chromium ${browser.version()} (Playwright headless shell, no GPU)`;
  result.machine.nproc = os.cpus().length;
  result.machine.cpu = os.cpus()[0]?.model;
  result.machine.loadavg = os.loadavg();
  result.machine.timezoneId = timezoneId;
  const text = JSON.stringify(result, null, 2);
  console.log(text);
  const ok = result.equality.pass && result.equality.all_runs_same;
  console.log('EQUALITY', ok ? 'PASS' : `FAIL first difference at byte ${result.equality.first_difference}`);
  if (jsonPath) {
    await mkdir(path.dirname(path.resolve(jsonPath)), { recursive: true });
    await writeFile(jsonPath, text + '\n');
  }
  code = ok ? 0 : 1;
} finally {
  if (browser) await browser.close();
  server.kill('SIGTERM');
}
process.exit(code);
