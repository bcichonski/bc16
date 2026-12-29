#!/usr/bin/env node
// Runs scripts/measurements/baseline.py on a built tree under Pyodide, in a module worker in Playwright's Chromium
// (#303, D-11): the same workloads and completion checks as the native run, at the emulator speed of Chrome.
//
// Usage: node scripts/measurements/web_baseline.mjs [--root PATH] [--timeout MINUTES] [baseline.py options]
//
// --root is a built tree (default: this repo); its src/ is copied into the worker's memory file system, so the tree is
// never written. baseline.py is always the one of this repo. --machine, --commit, --workload and --repeat are passed
// on to it. --timeout bounds the whole run (default 60).
//
// Needs Playwright with its Chromium in the global npm folder or on NODE_PATH, and network access to jsDelivr, where
// Pyodide (the version pinned by src/web/worker.js) comes from. Prints the Chromium and Pyodide versions, the host
// load average and the output of baseline.py. Exits with the exit code of baseline.py, 1 on any other failure or a
// timeout, 2 on a usage error.

import { execFileSync, execSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const BASELINE = 'scripts/measurements/baseline.py';
// What the sessions read from a built tree: sources, discs, ROM, objects, the reference BDOS.PRG and the size log.
const TREE_FILES = /\.(py|bdd|b81|o|prg|b|h|csv|map|bddmanifest)$/;
const DEFAULT_TIMEOUT_MINUTES = 60;

class UsageError extends Error {}

function parseArgs(argv) {
    const options = { root: REPO, timeout: DEFAULT_TIMEOUT_MINUTES, passed: [] };
    for (let i = 0; i < argv.length; i++) {
        const [name, inline] = argv[i].split(/=(.*)/s);
        if (name !== '--root' && name !== '--timeout') {
            options.passed.push(argv[i]);
            continue;
        }
        const value = inline ?? argv[++i];
        if (value === undefined) {
            throw new UsageError(name + ' needs a value');
        }
        if (name === '--root') {
            options.root = path.resolve(value);
        } else {
            options.timeout = Number(value);
            if (!(options.timeout > 0)) {
                throw new UsageError('--timeout needs a number of minutes above 0');
            }
        }
    }
    return options;
}

function loadPlaywright() {
    const require = createRequire(import.meta.url);
    try {
        return require('playwright'); // honours NODE_PATH
    } catch (error) {
        if (error.code !== 'MODULE_NOT_FOUND') {
            throw error;
        }
        const globalFolder = execSync('npm root -g', { encoding: 'utf8' }).trim();
        return require(path.join(globalFolder, 'playwright'));
    }
}

function pyodideVersion() {
    const worker = fs.readFileSync(path.join(REPO, 'src', 'web', 'worker.js'), 'utf8');
    const match = worker.match(/const PYODIDE_VERSION = "([^"]+)"/);
    if (!match) {
        throw new Error('no PYODIDE_VERSION in src/web/worker.js');
    }
    return match[1];
}

function gitCommit(root) {
    try {
        return execFileSync('git', ['rev-parse', '--short', 'HEAD'],
            { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim() || 'unknown';
    } catch {
        return 'unknown';
    }
}

// {path inside the worker's file system: path on this machine}
function packedFiles(root) {
    const src = path.join(root, 'src');
    if (!fs.existsSync(path.join(src, 'bc64.py'))) {
        throw new Error(root + ' is not a tree of this repository (no src/bc64.py)');
    }
    const files = new Map([['tools/' + BASELINE, path.join(REPO, BASELINE)]]);
    const walk = (folder) => {
        for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
            const full = path.join(folder, entry.name);
            if (entry.isDirectory() && entry.name !== '__pycache__') {
                walk(full);
            } else if (entry.isFile() && TREE_FILES.test(entry.name)) {
                files.set('tree/' + path.relative(root, full).split(path.sep).join('/'), full);
            }
        }
    };
    walk(src);
    return files;
}

const PAGE = '<!doctype html><meta charset="utf-8"><title>bc64 baseline</title>';

// The module worker: load Pyodide, fetch the packed files, run baseline.main and report its exit code.
const WORKER = `
const PY = [
    'import sys',
    'sys.dont_write_bytecode = True',
    'sys.path.insert(0, "/tools/scripts/measurements")',
    'sys.path.insert(0, "/tree/src")',
    'import baseline',
    'try:',
    '    code = baseline.main(list(ARGS))',
    'except SystemExit as stop:',
    '    code = stop.code',
    'sys.stdout.flush()',
    'sys.stderr.flush()',
    'code',
].join('\\n');

self.onmessage = async ({ data }) => {
    try {
        const url = 'https://cdn.jsdelivr.net/npm/pyodide@' + data.pyodide + '/';
        const { loadPyodide } = await import(url + 'pyodide.mjs');
        const pyodide = await loadPyodide({ indexURL: url });
        pyodide.setStdout({ batched: (text) => self.postMessage({ out: text }) });
        pyodide.setStderr({ batched: (text) => self.postMessage({ err: text }) });
        for (const name of data.files) {
            const response = await fetch('/files/' + name);
            if (!response.ok) {
                throw new Error('cannot load ' + name + ': HTTP ' + response.status);
            }
            const target = '/' + name;
            pyodide.FS.mkdirTree(target.slice(0, target.lastIndexOf('/')));
            pyodide.FS.writeFile(target, new Uint8Array(await response.arrayBuffer()));
        }
        const globals = pyodide.toPy({ ARGS: data.args });
        self.postMessage({ code: pyodide.runPython(PY, { globals }) });
    } catch (error) {
        self.postMessage({ failure: String(error && error.stack || error) });
    }
};
`;

function serve(files) {
    const server = http.createServer((request, response) => {
        const url = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
        const reply = (status, type, body) => {
            response.writeHead(status, { 'Content-Type': type });
            response.end(body);
        };
        if (url === '/') {
            reply(200, 'text/html', PAGE);
        } else if (url === '/worker.mjs') {
            reply(200, 'text/javascript', WORKER);
        } else if (url.startsWith('/files/') && files.has(url.slice('/files/'.length))) {
            reply(200, 'application/octet-stream', fs.readFileSync(files.get(url.slice('/files/'.length))));
        } else {
            reply(404, 'text/plain', 'not found');
        }
    });
    return new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(0, '127.0.0.1', () => resolve(server));
    });
}

function launchOptions() {
    const server = process.env.HTTPS_PROXY || process.env.https_proxy;
    return server ? { proxy: { server, bypass: '127.0.0.1,localhost' } } : {};
}

function loadAverage() {
    return os.platform() === 'win32' ? 'n/a' : os.loadavg()[0].toFixed(2);
}

async function run(options) {
    const version = pyodideVersion();
    const files = packedFiles(options.root);
    const args = ['--root', '/tree', ...options.passed];
    if (!options.passed.some((arg) => arg.split('=')[0] === '--commit')) {
        args.push('--commit', gitCommit(options.root));
    }
    const { chromium } = loadPlaywright();
    let server;
    let launching;
    let ended = false;
    let timer;
    try {
        server = await serve(files);
        const timeout = new Promise((resolve, reject) => {
            timer = setTimeout(() => reject(new Error('timeout after ' + options.timeout + ' minutes')),
                options.timeout * 60000);
        });
        const session = async () => {
            launching = chromium.launch(launchOptions());
            const browser = await launching;
            if (ended) {
                return; // the run ended during the launch; the cleanup closes the browser
            }
            console.log('Chromium ' + browser.version() + ', Pyodide ' + version
                + ', host load average (1 min) at start ' + loadAverage() + '.');
            const page = await browser.newPage();
            let finish;
            let fail;
            const finished = new Promise((resolve, reject) => {
                finish = resolve;
                fail = reject;
            });
            finished.catch(() => {}); // closing the browser before the await below is reached must not end the process
            page.on('crash', () => fail(new Error('the Chromium page crashed')));
            browser.on('disconnected', () => fail(new Error('Chromium stopped')));
            await page.exposeFunction('report', (message) => {
                if ('out' in message) {
                    console.log(message.out);
                } else if ('err' in message) {
                    console.error(message.err);
                } else if ('code' in message) {
                    finish(message.code);
                } else {
                    fail(new Error(message.failure));
                }
            });
            await page.goto('http://127.0.0.1:' + server.address().port + '/');
            await page.evaluate((start) => {
                const worker = new Worker('/worker.mjs', { type: 'module' });
                worker.onmessage = ({ data }) => window.report(data);
                worker.onerror = (event) => window.report({ failure: 'worker error: ' + event.message });
                worker.postMessage(start);
            }, { pyodide: version, files: [...files.keys()], args });
            const code = await finished;
            console.log('Host load average (1 min) at end ' + loadAverage() + '.');
            return code;
        };
        return await Promise.race([session(), timeout]);
    } finally {
        ended = true;
        clearTimeout(timer);
        // A launch still in progress is waited for, so that its browser is closed too; a failed one left none.
        const browser = await launching?.catch(() => undefined);
        await browser?.close();
        server?.closeAllConnections();
        server?.close();
    }
}

try {
    process.exitCode = await run(parseArgs(process.argv.slice(2)));
} catch (error) {
    console.error('web_baseline: ' + error.message);
    process.exitCode = error instanceof UsageError ? 2 : 1;
}
