# Web console spike (#263) — Pyodide worker

Throwaway spike for [docs/analysis/09-web-console.md](../../docs/analysis/09-web-console.md), option A:
the unchanged Python emulator runs under Pyodide 314.0.8 in a Web Worker, in slices; a keyboard
`IN` with no key queued raises `NeedInput` (a `BaseException`), ends the slice, and the PC is rewound
by one byte so the `IN` runs again when a key arrives. This branch is never merged.

The web console targets **Chrome only for now** (owner decision, 2026-12-10). The page is plain
HTML/JS (a module worker), so it could be tried in other browsers later.

Results: [RESULTS.md](RESULTS.md).

## Files

| File | Role |
| :--- | :--- |
| `spike_web.py` | `NeedInput`, `WebEnvironment`, `WebMachine.step(N)` (slice loop with an instruction count), micro-benchmarks, time-zone facts. Loads `src/bc64.py` as module `bc64_main` (in `src/`, `import bc64` finds the package). |
| `session.mjs` | the measured session, shared by the worker and Node: boot to `A>`, type `ls` + CR, run to the next `A>` (3 times, median), adaptive 30 ms slices, `step()` and `NeedInput` costs, time zone, byte compare with `dist/reference.out`. |
| `worker.js`, `index.html` | module Web Worker + page with a results table and copyable JSON. Open `index.html?auto` to start at once. |
| `package.py` | from a built tree: `dist/bc64py.zip` (emulator + `spike_web.py`), `dist/media/` (ROM, `os.bdd`, `utils.bdd`), `dist/reference.out` (console headless output of the same session, on disc copies). |
| `fetch_pyodide.sh` | vendors Pyodide 314.0.8 from npm (`npm pack`) into `pyodide/` (ignored). |
| `bench_native.py` | native CPython baseline, same `WebMachine` and loop; checks instruction counts against a plain `ScriptedEnvironment` run. |
| `bench_node.mjs` | the session under Pyodide in Node (V8, no worker). |
| `run_chromium.mjs` | serves this folder with `python3 -m http.server`, opens the page in Playwright Chromium (headless shell, `timezoneId: 'Europe/Warsaw'`, or `SPIKE_TZ`), collects the result, stops the server. |
| `summarize.py` | markdown tables (median over rounds) from `results/<engine>-<round>.json`. |

## Run it

From the repo root of this branch:

```bash
cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && cd ..
cd spike/web-console
./fetch_pyodide.sh                 # or: ./fetch_pyodide.sh /path/to/pyodide-314.0.8.tgz
python3 package.py                 # dist/ from ../../src
python3 bench_native.py --json results/native-1.json
TZ=Europe/Warsaw node bench_node.mjs --json results/node-1.json
PLAYWRIGHT_BROWSERS_PATH=/ms-playwright node run_chromium.mjs --json results/chromium-1.json
python3 summarize.py
```

Each script prints `EQUALITY PASS` (spike printer bytes == console headless output) and exits 0
on success. Playwright is taken from `./node_modules` or the global npm folder
(`npm install playwright-core` here if neither has it).

### In Chrome on your machine

```bash
cd spike/web-console        # after fetch_pyodide.sh and package.py
python3 -m http.server 8000
```

Open <http://localhost:8000/index.html> and press **Run** (or open `index.html?auto`). The page
needs an HTTP server (module worker, `fetch`); `file://` does not work. When it finishes it shows
the table and the raw JSON with a **Copy** button. Stop the server with Ctrl+C.
