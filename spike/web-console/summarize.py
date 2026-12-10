#!/usr/bin/env python3
"""Spike (#263): markdown tables from results/<engine>-<round>.json (median over rounds)."""
import glob
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINES = ("native", "node", "chromium")


def load(engine):
    files = sorted(glob.glob(os.path.join(HERE, "results", f"{engine}-*.json")))
    return [json.load(open(f)) for f in files]


def med(runs, getter):
    return statistics.median(getter(r) for r in runs)


def main():
    data = {e: load(e) for e in ENGINES}
    data = {e: r for e, r in data.items() if r}
    native = data["native"]
    nb = med(native, lambda r: r["boot"]["instr_per_s"])
    nl = med(native, lambda r: r["ls"]["instr_per_s"])
    print("| engine | rounds | Pyodide load ms | boot instr | boot ms | boot instr/s | ls instr | ls ms | ls instr/s | ratio to native (boot / ls) |")
    print("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for e, runs in data.items():
        b = med(runs, lambda r: r["boot"]["instr_per_s"])
        l = med(runs, lambda r: r["ls"]["instr_per_s"])
        print(f"| {runs[0]['engine']} | {len(runs)} | {med(runs, lambda r: r['load_ms']):.0f} "
              f"| {runs[0]['boot']['instructions']} | {med(runs, lambda r: r['boot']['ms']):.0f} | {b:,.0f} "
              f"| {runs[0]['ls']['instructions']} | {med(runs, lambda r: r['ls']['ms']):.0f} | {l:,.0f} "
              f"| {b / nb:.2f} / {l / nl:.2f} |")
    print()
    print("| engine | no-op call µs | step(0) µs | step(1) µs | step(100) µs | step(5000) µs | slice overhead at N=5000 | NeedInput step from JS µs | NeedInput step in Python µs | bare raise+rewind µs |")
    print("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for e, runs in data.items():
        so = lambda k: med(runs, lambda r: r["step_overhead"][k]["us_per_call"])
        js = (f"{med(runs, lambda r: r['need_input']['step_from_js_us']):.2f}"
              if "step_from_js_us" in runs[0]["need_input"] else "n/a (Python loop)")
        print(f"| {e} | {med(runs, lambda r: r['step_overhead']['noop_call_us']):.3f} "
              f"| {med(runs, lambda r: r['step_overhead']['n0_us_per_call']):.2f} "
              f"| {so('n1'):.2f} | {so('n100'):.1f} | {so('n5000'):.0f} "
              f"| {100 * med(runs, lambda r: r['step_overhead']['share_at_5000']):.3f} % "
              f"| {js} | {med(runs, lambda r: r['need_input']['step_in_python_us']):.2f} "
              f"| {med(runs, lambda r: r['need_input']['raise_rewind_only_us']):.3f} |")
    print()
    print("| engine | adaptive (30 ms) boot / ls instr/s | slices boot / ls | equal |")
    print("| :--- | ---: | ---: | :--- |")
    for e, runs in data.items():
        if "adaptive" not in runs[0]:
            continue
        print(f"| {e} | {med(runs, lambda r: r['adaptive']['boot']['instr_per_s']):,.0f} / "
              f"{med(runs, lambda r: r['adaptive']['ls']['instr_per_s']):,.0f} "
              f"| {runs[0]['adaptive']['slices']['boot']} / {runs[0]['adaptive']['slices']['ls']} "
              f"| {all(r['adaptive']['equal'] for r in runs)} |")
    print()
    for e, runs in data.items():
        eq = [r["equality"]["pass"] and r["equality"]["all_runs_same"] for r in runs]
        extra = ""
        if e == "native":
            extra = f", console counts equal: {all(r['console_counts']['counts_equal_spike'] for r in runs)}"
        print(f"- {e}: equality {'PASS' if all(eq) else 'FAIL'} in {len(runs)} rounds "
              f"({runs[0]['equality']['actual_len']} bytes){extra}; NeedInput left state unchanged: "
              f"{all(r['need_input']['state_unchanged'] for r in runs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
