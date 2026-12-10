# Spike #263 — results

Measured 2026-12-10, 08:43–08:44 local (CET), in the dev sandbox. Pyodide **314.0.8** (Python
3.14.2), vendored from npm. Session: power-on with `os.bdd` in A and `utils.bdd` in B (fresh copies),
run to the first `A>` (boot), type `ls` + Enter (CR), run to the next `A>` (`ls`). Fixed slices of
5000 instructions; wall time excludes the Pyodide load. Every engine ran 3 rounds, one engine at a
time; each round runs the session 3 times and keeps the median; the tables give the median of the
3 rounds. Raw JSON of every round is in `results/`; round 1 is copied below.

**Verdict: option A confirmed.** The rewind does not change the output (byte equal, equal
instruction counts), a `NeedInput` slice costs ~12 µs (rule: > 1 ms would fail) and the fixed slice
overhead is 0.04 % of a 5000-instruction slice (rule: > 10 % would fail). Option B is not needed.

## Speed and costs

| engine | rounds | Pyodide load ms | boot instr | boot ms | boot instr/s | ls instr | ls ms | ls instr/s | ratio to native (boot / ls) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| native CPython | 3 | 0 | 52742 | 103 | 511,815 | 238377 | 460 | 518,185 | 1.00 / 1.00 |
| Node v24.23.0 (V8 13.6.233.17-node.66) | 3 | 1742 | 52742 | 201 | 262,198 | 238377 | 871 | 273,563 | 0.51 / 0.53 |
| Chromium 153.0.8010.12 (Playwright headless shell, no GPU) | 3 | 1886 | 52742 | 212 | 249,018 | 238377 | 897 | 265,690 | 0.49 / 0.51 |

| engine | no-op call µs | step(0) µs | step(1) µs | step(100) µs | step(5000) µs | slice overhead at N=5000 | NeedInput step from JS µs | NeedInput step in Python µs | bare raise+rewind µs |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| native | 0.034 | 2.95 | 5.23 | 190.4 | 9455 | 0.031 % | n/a (Python loop) | 4.29 | 0.348 |
| node | 0.769 | 8.01 | 16.27 | 379.3 | 18926 | 0.042 % | 12.17 | 8.84 | 0.703 |
| chromium | 0.725 | 7.46 | 14.90 | 396.2 | 19230 | 0.041 % | 11.77 | 9.22 | 0.736 |

| engine | adaptive (30 ms) boot / ls instr/s | slices boot / ls | equal |
| :--- | ---: | ---: | :--- |
| node | 266,605 / 274,654 | 7 / 29 | True |
| chromium | 268,818 / 269,049 | 8 / 31 | True |

- native: equality PASS in 3 rounds (237 bytes), console counts equal: True; NeedInput left state unchanged: True
- node: equality PASS in 3 rounds (237 bytes); NeedInput left state unchanged: True
- chromium: equality PASS in 3 rounds (237 bytes); NeedInput left state unchanged: True

- instr/s counts executed instructions only (sum of slice counts; the `IN` that raised `NeedInput`
  is not counted, it is counted when it re-runs). Native uses the same `WebMachine` and slice loop
  (`bench_native.py`), so the ratio is like for like.
- Pyodide runs the emulator at about **0.5× native**: ~265k instr/s in Chromium and Node versus
  ~515k natively on this CPU. (The doc's 187k native figure was measured with a counting wrapper
  on another run; an exploratory native run here at 08:37 gave 363k/465k, so CPU frequency varies
  between runs; the three rounds above were consistent: native 494k–533k, Chromium 246k–272k.)
- Pyodide load (`loadPyodide`, from the local server / disk): ~1.7 s in Node, ~1.9 s in Chromium.
  Plus code + media unpack, not timed separately (a 22 KB zip and two 256 KB discs).
- `step(0)` runs no instruction: it is the fixed cost of a slice (JS→Python call, `inc_pc(0)`,
  try/finally). At N = 5000 it is 0.04 % of the slice. A bare JS→Python call is ~0.75 µs.
- `NeedInput`: a `step(5000)` at the `A>` prompt with no key raises at once and rewinds; 10 000
  repetitions. From JS ~12 µs per call, inside Python ~9 µs (native 4.3 µs); the bare
  raise + catch + `pc.inc(-1)` is < 1 µs. After the 20 000 such calls (10 000 from JS, 10 000 in Python) the machine's instruction count
  and output were unchanged (`state_unchanged: true`).
- Adaptive slices (target 30 ms) settle at ~8000 instructions per slice and give the same speed
  and the same output.
- Chromium is the Playwright headless shell (no GPU); `crossOriginIsolated: false`, so
  `performance.now()` is coarsened, which is why every micro-timing is a loop of many calls.

## Equality (rewind check)

- `dist/reference.out` = printer bytes of the plain console headless run
  `printf 'ls\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_2_0.b81 --disk-a A.bdd --disk-b B.bdd --output reference.out`
  (copies of the discs; ends with `EndOfInput` at the second `A>`), written by `package.py`.
- Spike output (boot + `ls`, 237 bytes) == reference: **PASS** in native, Node and Chromium, in every
  run (first difference: none). The adaptive-slice session is equal too.
- Instruction counts: spike 52 742 (boot) + 238 377 (`ls`); a plain `ScriptedEnvironment` run
  counted the same way gives the same two numbers (`console_counts`, **PASS**).

## Time zone

| engine | JS `Intl` zone / offset | Python `datetime.now()` hour / `utcoffset` | Python `time.tzname` | match |
| :--- | :--- | :--- | :--- | :--- |
| native CPython (host `TZ=CET-1`) | – | 8 / +60 min | `CET, CET` | – |
| Node 24 + Pyodide (`TZ=Europe/Warsaw`) | `Europe/Warsaw` / +60 | 8 / +60 min | `UTC+0100, UTC+0200` | yes |
| Chromium + Pyodide (`timezoneId: 'Europe/Warsaw'`) | `Europe/Warsaw` / +60 | 8 / +60 min | `UTC+0100, UTC+0200` | yes |
| Chromium + Pyodide (`SPIKE_TZ=America/New_York`) | `America/New_York` / −300 | 2 / −300 min | `UTC-0500, UTC-0400` | yes |
| Chromium + Pyodide (`SPIKE_TZ=Asia/Kolkata`) | `Asia/Calcutta` / +330 | 13 / +330 min | `UTC+0530, UTC+0530` | yes |
| Node 24 + Pyodide (`TZ=UTC`) | `UTC` / 0 | 7 / 0 min | `UTC-0000, UTC-0000` | yes |

The last three rows are extra checks (08:45–08:46), because Europe/Warsaw has the same offset as
the sandbox host (`TZ=CET-1`); in each, Python follows the zone the browser/Node was given, not the
host. (JSON not kept; rerun with `SPIKE_TZ=... node run_chromium.mjs`.)

- **Python under Pyodide is not UTC**: Emscripten takes local time from the JS `Date` of the page,
  so `datetime.now()` (what the bc64 `Clock` device reads) is the browser's local time, including
  the DST rule (`tzname` lists both offsets). **No fix is needed.**
- `time.tzset` does not exist in Pyodide (`tzset_available: false`); setting `os.environ['TZ']`
  (tried: the `Intl` IANA name and a POSIX offset string `<+0100>-1:00`) changes nothing: local time
  stays the browser's. So the `TZ`-from-`Intl` fix is not needed (and, without `tzset`, would not
  work). Only the zone names differ (`UTC+0100` instead of `CET`); the emulator never shows them.

## Machine notes

- CPU: Intel Core i7-9750H @ 2.60 GHz, `nproc` 12 (sandbox VM, shared machine), Linux
  7.0.14-sailor.8 x86_64.
- Load average during the runs (1-min): 0.13–1.21 (start 08:43:22 0.13; end 08:44:37 1.06); per-run
  values are in each JSON's `machine.loadavg`.
- Native: CPython 3.14.4. Node v24.23.0 (V8 13.6). Chromium 153.0.8010.12 headless shell
  (Playwright 1.63, `/ms-playwright/chromium_headless_shell-1243`).
- Chrome only (owner decision 2026-12-10); no other browser was measured.

## Commands

```bash
cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && cd ../spike/web-console
./fetch_pyodide.sh /tmp/claude-1000/s/883585948687/scratchpad/pyodide-314.0.8.tgz   # here: tarball from `npm pack pyodide@314.0.8`
python3 package.py
for round in 1 2 3; do
  python3 bench_native.py --json results/native-$round.json
  TZ=Europe/Warsaw node bench_node.mjs --json results/node-$round.json
  PLAYWRIGHT_BROWSERS_PATH=/ms-playwright node run_chromium.mjs --json results/chromium-$round.json
done
python3 summarize.py
```

## Raw JSON (round 1)

### native

```json
{
  "engine": "native CPython",
  "python_version": "3.14.4",
  "load_ms": 0,
  "fixed_slice": 5000,
  "machine": {
    "nproc": 12,
    "python": "3.14.4",
    "platform": "Linux-7.0.14-sailor.8-x86_64-4k-x86_64-with-glibc2.43",
    "loadavg": [
      0.13134765625,
      0.09619140625,
      0.14501953125
    ],
    "cpu": "Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz"
  },
  "boot": {
    "instructions": 52742,
    "ms": 103.04889999997613,
    "state": "wait",
    "instr_per_s": 511815
  },
  "ls": {
    "instructions": 238377,
    "ms": 460.02339999995456,
    "state": "wait",
    "instr_per_s": 518185
  },
  "runs": [
    {
      "boot_ms": 100.84509999978764,
      "ls_ms": 441.0377999997763,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 103.04889999997613,
      "ls_ms": 460.02339999995456,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 106.48240000000442,
      "ls_ms": 470.0358000000051,
      "boot_instr": 52742,
      "ls_instr": 238377
    }
  ],
  "equality": {
    "pass": true,
    "actual_len": 237,
    "expected_len": 237,
    "first_difference": null,
    "all_runs_same": true
  },
  "console_counts": {
    "boot": 52742,
    "ls": 238377,
    "output_equals_reference": true,
    "counts_equal_spike": true
  },
  "step_overhead": {
    "noop_call_us": 0.0279999999975189,
    "n1": {
      "reps": 2000,
      "us_per_call": 5.2313999999569205,
      "us_per_instr": 5.2313999999569205
    },
    "n100": {
      "reps": 500,
      "us_per_call": 190.52239999928133,
      "us_per_instr": 1.9052239999928133
    },
    "n5000": {
      "reps": 30,
      "us_per_call": 9464.919999997315,
      "us_per_instr": 1.892983999999463
    },
    "n0_us_per_call": 3.2482250000157364,
    "fixed_cost_us": 3.2482250000157364,
    "share_at_5000": 0.0003431856793313264
  },
  "need_input": {
    "reps": 10000,
    "step_in_python_us": 4.279189999988375,
    "raise_rewind_only_us": 0.35859899999650224,
    "state_unchanged": true
  },
  "timezone": {
    "python_default": {
      "datetime_now": "2026-12-10T08:43:25",
      "utc_now": "2026-12-10T07:43:25+00:00",
      "tzname": [
        "CET",
        "CET"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "TZ_env": "CET-1",
      "clock_hour": 8
    }
  }
}
```

### node

```json
{
  "engine": "Node v24.23.0 (V8 13.6.233.17-node.66)",
  "pyodide_version": "314.0.8",
  "python_version": "3.14.2",
  "load_ms": 1777.5240000000001,
  "fixed_slice": 5000,
  "boot": {
    "instructions": 52742,
    "ms": 200.42140000000018,
    "state": "wait",
    "instr_per_s": 263156
  },
  "ls": {
    "instructions": 238377,
    "ms": 869.4918000000002,
    "state": "wait",
    "instr_per_s": 274157
  },
  "runs": [
    {
      "boot_ms": 210.57450000000017,
      "ls_ms": 879.19,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 199.0063,
      "ls_ms": 869.4918000000002,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 200.42140000000018,
      "ls_ms": 863.1277,
      "boot_instr": 52742,
      "ls_instr": 238377
    }
  ],
  "equality": {
    "pass": true,
    "actual_len": 237,
    "expected_len": 237,
    "first_difference": null,
    "all_runs_same": true
  },
  "adaptive": {
    "boot": {
      "state": "wait",
      "instructions": 52742,
      "ms": 192.5652,
      "instr_per_s": 273892
    },
    "ls": {
      "state": "wait",
      "instructions": 238377,
      "ms": 850.9288999999999,
      "instr_per_s": 280137
    },
    "slices": {
      "boot": 7,
      "ls": 29,
      "last_n": 8099
    },
    "target_ms": 30,
    "equal": true
  },
  "step_overhead": {
    "noop_call_us": 0.7688700000000154,
    "n1": {
      "reps": 2000,
      "us_per_call": 16.272950000000037,
      "us_per_instr": 16.272950000000037
    },
    "n100": {
      "reps": 500,
      "us_per_call": 369.6301999999996,
      "us_per_instr": 3.696301999999996
    },
    "n5000": {
      "reps": 30,
      "us_per_call": 17740.653333333314,
      "us_per_instr": 3.5481306666666628
    },
    "n0_us_per_call": 8.089334999999982,
    "fixed_cost_us": 8.089334999999982,
    "share_at_5000": 0.00045597728832233865
  },
  "need_input": {
    "reps": 10000,
    "step_from_js_us": 12.581910000000061,
    "step_in_python_us": 8.842200000000044,
    "raise_rewind_only_us": 0.6913250000000026,
    "state_unchanged": true
  },
  "timezone": {
    "js_intl_timezone": "Europe/Warsaw",
    "js_offset_min": 60,
    "js_local_hour": 8,
    "js_local": "Thu Dec 10 2026 08:43:27 GMT+0100 (Central European Standard Time)",
    "python_default": {
      "datetime_now": "2026-12-10T08:43:27",
      "utc_now": "2026-12-10T07:43:27+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "clock_hour": 8
    },
    "python_matches_js": true,
    "fix_iana": {
      "TZ": "Europe/Warsaw",
      "datetime_now": "2026-12-10T08:43:33",
      "utc_now": "2026-12-10T07:43:33+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "TZ_env": "Europe/Warsaw",
      "clock_hour": 8,
      "tzset_available": false,
      "matches_js": true
    },
    "fix_posix_offset": {
      "TZ": "<+0100>-1:00",
      "datetime_now": "2026-12-10T08:43:33",
      "utc_now": "2026-12-10T07:43:33+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "TZ_env": "<+0100>-1:00",
      "clock_hour": 8,
      "tzset_available": false,
      "matches_js": true
    }
  },
  "machine": {
    "nproc": 12,
    "cpu": "Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz",
    "loadavg": [
      0.34,
      0.14,
      0.16
    ],
    "platform": "linux 7.0.14-sailor.8-x86_64-4k",
    "TZ_env": "Europe/Warsaw"
  }
}
```

### chromium

```json
{
  "engine": "Chromium 153.0.8010.12 (Playwright headless shell, no GPU)",
  "pyodide_version": "314.0.8",
  "python_version": "3.14.2",
  "load_ms": 1977.3000000002794,
  "fixed_slice": 5000,
  "boot": {
    "instructions": 52742,
    "ms": 211.8000000002794,
    "state": "wait",
    "instr_per_s": 249018
  },
  "ls": {
    "instructions": 238377,
    "ms": 923.7000000001863,
    "state": "wait",
    "instr_per_s": 258068
  },
  "runs": [
    {
      "boot_ms": 224.6999999997206,
      "ls_ms": 938.7999999998137,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 211.8000000002794,
      "ls_ms": 923.7000000001863,
      "boot_instr": 52742,
      "ls_instr": 238377
    },
    {
      "boot_ms": 207.10000000009313,
      "ls_ms": 923,
      "boot_instr": 52742,
      "ls_instr": 238377
    }
  ],
  "equality": {
    "pass": true,
    "actual_len": 237,
    "expected_len": 237,
    "first_difference": null,
    "all_runs_same": true
  },
  "adaptive": {
    "boot": {
      "state": "wait",
      "instructions": 52742,
      "ms": 210.1999999997206,
      "instr_per_s": 250913
    },
    "ls": {
      "state": "wait",
      "instructions": 238377,
      "ms": 920.8999999999069,
      "instr_per_s": 258852
    },
    "slices": {
      "boot": 8,
      "ls": 31,
      "last_n": 7663
    },
    "target_ms": 30,
    "equal": true
  },
  "step_overhead": {
    "noop_call_us": 0.725,
    "n1": {
      "reps": 2000,
      "us_per_call": 14.200000000186265,
      "us_per_instr": 14.200000000186265
    },
    "n100": {
      "reps": 500,
      "us_per_call": 413.6000000005588,
      "us_per_instr": 4.136000000005588
    },
    "n5000": {
      "reps": 30,
      "us_per_call": 19229.999999996897,
      "us_per_instr": 3.8459999999993792
    },
    "n0_us_per_call": 8.769999999995344,
    "fixed_cost_us": 8.769999999995344,
    "share_at_5000": 0.00045605824232952463
  },
  "need_input": {
    "reps": 10000,
    "step_from_js_us": 12.05,
    "step_in_python_us": 9.379999999999988,
    "raise_rewind_only_us": 0.8220000000000027,
    "state_unchanged": true
  },
  "timezone": {
    "js_intl_timezone": "Europe/Warsaw",
    "js_offset_min": 60,
    "js_local_hour": 8,
    "js_local": "Thu Dec 10 2026 08:43:36 GMT+0100 (Central European Standard Time)",
    "python_default": {
      "datetime_now": "2026-12-10T08:43:36",
      "utc_now": "2026-12-10T07:43:36+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "clock_hour": 8
    },
    "python_matches_js": true,
    "fix_iana": {
      "TZ": "Europe/Warsaw",
      "datetime_now": "2026-12-10T08:43:42",
      "utc_now": "2026-12-10T07:43:42+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "TZ_env": "Europe/Warsaw",
      "clock_hour": 8,
      "tzset_available": false,
      "matches_js": true
    },
    "fix_posix_offset": {
      "TZ": "<+0100>-1:00",
      "datetime_now": "2026-12-10T08:43:42",
      "utc_now": "2026-12-10T07:43:42+00:00",
      "tzname": [
        "UTC+0100",
        "UTC+0200"
      ],
      "timezone_s": -3600,
      "utcoffset_min": 60,
      "TZ_env": "<+0100>-1:00",
      "clock_hour": 8,
      "tzset_available": false,
      "matches_js": true
    }
  },
  "machine": {
    "hardwareConcurrency": 12,
    "userAgent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/153.0.8010.12 Safari/537.36",
    "crossOriginIsolated": false,
    "nproc": 12,
    "cpu": "Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz",
    "loadavg": [
      0.44,
      0.17,
      0.17
    ],
    "timezoneId": "Europe/Warsaw"
  }
}
```

