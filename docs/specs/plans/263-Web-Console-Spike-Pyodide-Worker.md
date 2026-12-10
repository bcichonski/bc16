# Web Console Spike: Pyodide Worker Boots os.bdd, Measures Speed and the IN Rewind Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It does not contain implementation code.

---

## 1. Problem Statement

*   **Context**: `docs/analysis/09-web-console.md` chooses option A for the web console (#6): the Python
    emulator runs under Pyodide in a Web Worker, in `Bc64.run(N)` slices, and a keyboard `IN` with no
    key queued raises `NeedInput`, ends the slice and is re-run later (PC rewound by one byte). All
    speed figures in the doc are native CPython (~187k instr/s, section 1); nothing has run in a
    browser yet. Steps 2–4 of the delivery plan (#275–#279) depend on the spike confirming A.
*   **Goal**: a throwaway spike that boots the real ROM with `os.bdd` in A and `utils.bdd` in B inside
    a Pyodide worker, types `ls`, and measures: instr/s (boot to `A>`, then `ls`), equality of the
    `ls` output with a headless console run, the cost of one slice call and of raising `NeedInput`,
    and Pyodide's local time zone. Findings go into the design doc and onto #6.
*   **In scope**: the spike (outside the merged tree), measurements, the design-doc update, a summary
    comment on #6.
*   **Out of scope**: any change to `src/` (the real `bc64_web.py`, `bc64_machine.py` and media
    switch are #275–#277), xterm, the page MVP, site build, Pages deploy.

### 1.1 Technical Summary

*   **Touched**: `docs/analysis/09-web-console.md` only (merged). Spike files live on a separate,
    unmerged branch `ai/spike/263-pyodide-worker` under `spike/web-console/`.
*   **New patterns**: none in the product; the spike carries a minimal `NeedInput` environment and a
    slice loop modelled on design sections 3.2/3.3.
*   **Infrastructure changes**: none.
*   **End state**: the design doc has a measured "Pyodide (browser)" table next to the native one, a
    verdict on option A vs B, the time-zone finding, and the open rows the owner still has to fill
    (Firefox, Safari) with the exact command/page to do it.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Service | Technical Owner |
| :--- | :--- |
| bc16 emulator / web console design | repo owner (bcichonski) |

```mermaid
flowchart LR
  page[index.html: pre + results] -- postMessage --> worker[worker.js]
  worker -- loadPyodide --> pyo[Pyodide 314.0.8, vendored from npm]
  worker -- unpack --> zip[bc64py.zip: bc8183_isa.py, bc64.py, bc64/*.py + spike_web.py]
  worker -- FS --> media[ROM .b81, os.bdd, utils.bdd]
  bench[bench_node.mjs] -- loadPyodide --> pyo
  pw[run_chromium.mjs: Playwright Chromium] -- opens --> page
```

```mermaid
sequenceDiagram
  participant W as worker.js
  participant P as Python (spike_web)
  W->>P: create machine (ROM, A=os.bdd, B=utils.bdd)
  loop slices
    W->>P: step(N)
    P-->>W: running / wait / halted + output bytes
  end
  Note over W,P: first "wait" = A> prompt: record instr + time
  W->>P: type "ls\r"
  loop slices until next wait
    W->>P: step(N)
  end
  W-->>W: report instr/s, output, timings
```

### 2.2 External Contracts & Evidence

N/A — Internal story. (Pyodide is a browser runtime, used through its documented `loadPyodide`,
`pyodide.FS`, `pyodide.unpackArchive` and `runPython` API; the vendored npm package is the source.)

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Browsers | AC: Chrome, Firefox and Safari | Sandbox: only Playwright Chromium; Firefox/WebKit download blocked by policy; Safari needs macOS | Firefox/Safari cannot be measured here | **A1, owner 2026-12-10: "we can support only chrome for now".** Measure Chromium (+ Node/V8 as a second engine data point). Firefox/Safari are out of scope; the doc records Chrome-only support for now as an owner decision. AC 1's Firefox/Safari part is moot by that decision (stated in the PR). |
| PC rewind | Issue: "rewinds PC by one byte" | `op_IN` does `inc_pc(1)` before `iobus.read_byte` | none — the spike confirms it by output equality | as designed |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64.py` (`Bc64`, `run`, `import_rom`, `write_top_kil`) | the machine the spike drives; imported as a module from the zip (in Pyodide's FS the script and the package must both be importable — the spike must handle the `bc64` script-vs-package name clash, e.g. by loading the script under another module name) | Reference |
| `src/bc64/bc64_env.py` (`Environment`, `ScriptedEnvironment`) | base for the spike's web environment; disk prompts answered like `ScriptedEnvironment` (the media switch is #276) | Reference |
| `src/bc64/bc8183_cpu.py` (`op_IN`, `inc_pc`, `run_next_opcode`) | rewind point; `run_next_opcode` re-raises `Exception` with a dump, so `NeedInput` must be a `BaseException` | Reference |
| `src/bc64/bc64_io.py` (`Clock`) | `datetime.now()`: time-zone check | Reference |
| `docs/analysis/09-web-console.md` sections 1, 7, 8 | findings land here | Change |
| spike branch `spike/web-console/` | throwaway spike | New (unmerged) |

### 2.4 Key Algorithms & Behaviour

*   **Slice loop**: as design 3.3 — run N instructions; `NeedInput` ends the slice, PC −1, state
    `wait`; output drained per slice. Slice size adapted to ~30 ms, but measurements are taken with
    fixed counts too so numbers are comparable.
*   **instr/s**: count instructions actually executed (sum of slice counts; a slice ending in `wait`
    counts the instructions before the `IN`). Report boot (power-on → first `wait`) and `ls` (keys
    typed → next `wait`) separately: instructions, wall ms, instr/s. Wall time excludes Pyodide load
    (reported separately as load time).
*   **Equivalence**: the printer bytes of the spike session (boot + `ls`) must equal those of a native
    headless console run with the same input (`ls`, then stop at the next prompt) on the same ROM and
    discs; also equal instruction counts at both prompts.
*   **Costs**: (a) per-slice overhead: time of `step(N)` from JS for small N (e.g. 1, 100) vs large N,
    giving the fixed cost of crossing JS↔Python; (b) `NeedInput`: time of a `step` that immediately
    raises at the prompt and rewinds, repeated many times. Same micro-benchmarks run on native CPython
    for reference.
*   **Time zone**: in the worker, compare Python `datetime.now()` / `time.tzname` / offset with JS
    `Intl.DateTimeFormat().resolvedOptions().timeZone` and `new Date().getTimezoneOffset()`; run the
    browser with a non-UTC zone (Playwright `timezoneId`, e.g. `Europe/Warsaw`) so a UTC default shows.
    If Python reports UTC, verify that setting `TZ` (e.g. `os.environ['TZ']` + `time.tzset()`) from
    `Intl` fixes it, and record the exact fix.

---

## 3. Key Decisions & Assumptions

*   **Decision — spike code is not merged** (issue: "Nothing from the spike is merged"). It is
    committed on a separate branch `ai/spike/263-pyodide-worker` (cut from `origin/master`, own
    worktree `/c/workspace/bc16-263-spike`), pushed for the owner to run, never opened as a PR. The
    story PR carries only the plan files and the design-doc update.
*   **Decision — Pyodide is vendored from npm** (`pyodide@314.0.8` via `npm pack`; jsdelivr is blocked
    here). On the spike branch the runner fetches it with `npm pack` into an ignored folder; the
    tarball is never committed. The worker loads it from the local server, not a CDN.
*   **Decision — engines measured here** (A1): Chromium (Playwright headless shell, `/ms-playwright`) and
    Node 24 (V8, worker-less). **The web console supports only Chrome for now** (owner, 2026-12-10);
    Firefox and Safari are not measured and not handed off. The spike page stays plain HTML/JS, so
    they can be tried later. Not routing around the blocked download (sandbox policy).
*   **Decision — native baseline re-measured** in the same session with the same counting method and
    the same `ls` session, so the ratio is like for like (the doc's 187k was measured with a counting
    wrapper).
*   **Decision — headless (no GPU) Chromium numbers are reported as such**; JS/WASM speed in headless
    shell matches headed Chrome closely enough for an order-of-magnitude verdict.
*   **Decision — verdict rule**: option A stands unless the rewind changes output, or `NeedInput` /
    slice overhead is a material share of a slice (rule of thumb: > 1 ms per `NeedInput`, or slice
    overhead > 10 % at N = 5000). Otherwise B is not needed.
*   **Decision — size log skipped**: estimated code-length change of the BC64 programs: 0 % (no
    `src/` change).
*   **Decision — no repo tests**: nothing merged runs; the spike has its own check script (output
    equality). No test pinned to doc text (owner rule).
*   **Assumption**: the build pipeline (`./buildos && ./buildtools && ./buildapps && ./makedisc`) works
    in the worktree as on master; the ROM and discs for the spike come from it.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Pyodide version | `314.0.8` (npm) | latest on npm, reachable here | spike runner |
| Session | boot to `A>`, then `ls` + Enter, stop at next `A>` | AC | spike + native baseline |
| Discs | fresh `os.bdd` in A, `utils.bdd` in B (copies) | issue scope | spike |
| Spike location | branch `ai/spike/263-pyodide-worker`, `spike/web-console/` | not merged | git |
| Browser time zone for the check | `Europe/Warsaw` | non-UTC, owner's zone | Playwright context |
| Findings place | `09-web-console.md` section 1 (measured table) and 8 (risk row update) | AC 5 | doc |

### 3.2 Open Questions

None. (Firefox/Safari measurements are a known gap handed to the owner, not a planning doubt.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Spike: Pyodide worker + benchmarks, measured in Node and Chromium | — | `High` |
| `T2` | Record findings in the design doc | `T1` | `Low` |

### T1 — Spike: Pyodide worker + benchmarks, measured in Node and Chromium

*   **Goal**: build and run the spike; produce a results file with every measurement in §2.4.
*   **Where**: worktree `/c/workspace/bc16-263-spike` on branch `ai/spike/263-pyodide-worker` from
    `origin/master`; files in `spike/web-console/` (README, `spike_web.py`, `worker.js`,
    `index.html`, a packaging script that builds the ROM/discs zip from a built tree, `bench_node.mjs`,
    `run_chromium.mjs`, `bench_native.py`, a `.gitignore` for the vendored Pyodide and built media).
    Commit there (no push — the orchestrator pushes). Never edit `src/` on either branch.
*   **Definition of Done**:
    *   build the pipeline in the spike worktree; package the emulator zip + ROM + both discs;
    *   in Node and Chromium: boot to `A>`, `ls`, collect instructions / ms / instr/s for boot and `ls`,
        Pyodide load time, slice-overhead and `NeedInput` micro-timings, time-zone facts (Chromium run
        with `timezoneId: Europe/Warsaw`; check whether `TZ` from `Intl` fixes a UTC default);
    *   native CPython: same session and micro-timings;
    *   equality: spike printer output == native headless output for the same session (byte compare,
        printed as a pass/fail with first-difference offset);
    *   `spike/web-console/RESULTS.md` holds the tables, raw JSON per engine, machine notes (CPU, load),
        and exact commands; README explains how the owner runs the page in Firefox and Safari.
*   **Test expectations**: the spike's own equality check passes; no repo tests added or changed.
*   **Tests to modify**: None.

### T2 — Record findings in the design doc

*   **Amended in**: A1
*   **Goal**: AC 5 (design doc part): update `docs/analysis/09-web-console.md` in this worktree
    (`/c/workspace/bc16-263`).
*   **Definition of Done**: section 1 gains a "Measured under Pyodide" table (engine, Pyodide version,
    boot and `ls` instr/s, ratio to native, load time), the rewind result, the `step`/`NeedInput`
    costs and the verdict (A confirmed or fall back to B); section 3.6 time-zone bullet states the
    finding and the fix if needed; section 7 step 1 / section 8 first risk row reflect the measured
    numbers; the doc states the owner decision (2026-12-10) that the web console supports only
    Chrome for now, and every place that says "three browsers" or Chrome, Firefox and Safari
    (section 7 steps 1 and 3, section 5 if present) says Chrome; the spike branch is named as where
    the spike lives. The intro line
    "Nothing here is implemented yet" stays true. Keep the doc's style (short sentences, tables).
*   **Test expectations**: none (docs only).
*   **Tests to modify**: None.

---

## 5. Verification

*   T1: spike equality check passes; RESULTS.md complete for Node, Chromium and native.
*   T2: doc renders; numbers match RESULTS.md.
*   Story gates: docs-only change in the merged tree → no unit/e2e run needed beyond
    `python3 run_tests.py --group unit < /dev/null` as a sanity check (owner rule: scripts/docs only →
    own tests); `--changed origin/master --tier quick` selects nothing.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Meaning evidenced separately | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | the one assumption (build works) is verified in T1, not a correctness doubt |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 depends on T1's numbers |
| Required infra reflected | N/A | |

Self-review: AC 1's Firefox/Safari part is moot by the owner's Chrome-only decision (A1); the PR
states it. AC 5's "summarised on #6" is done by /grind at finalize (a comment on #6).

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner: support only Chrome for now; drop Firefox/Safari measurements and hand-off | accepted (owner decision, AC 1 narrowed by its owner) | §2.2 conflict log, §3 engines decision, T2 DoD (Amended in A1), §5 owner step removed, §6 note |
