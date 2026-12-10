#!/usr/bin/env python3
"""Spike (#263): native CPython baseline, like for like with the Pyodide runs.

    python3 package.py && python3 bench_native.py [--json results/native.json]

Drives spike_web.WebMachine exactly as session.js does (fixed 5000-instruction slices,
NeedInput env, output drained per slice), with the same micro-benchmarks. Also:
- counts the instructions of a plain ScriptedEnvironment run (the console headless
  environment) up to each prompt, to check the counts match;
- compares the spike output with dist/reference.out (the console headless output written
  by package.py) byte for byte and prints PASS/FAIL with the first difference.
Runs on copies of the discs (temp dir).
"""
import argparse
import io
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(HERE, "dist")
SRC = os.path.abspath(os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
import spike_web  # noqa: E402

FIXED_SLICE = 5000
STEP_PLAN = ((1, 2000), (100, 500), (5000, 30))   # same as session.js
RUNNING, WAIT = spike_web.RUNNING, spike_web.WAIT


def compare(actual, expected):
    n = min(len(actual), len(expected))
    first = next((i for i in range(n) if actual[i] != expected[i]), None)
    if first is None and len(actual) != len(expected):
        first = n
    res = {"pass": first is None, "actual_len": len(actual), "expected_len": len(expected),
           "first_difference": first}
    if first is not None:
        res["actual_context"] = list(actual[max(0, first - 16):first + 16])
        res["expected_context"] = list(expected[max(0, first - 16):first + 16])
    return res


class Discs:
    def __init__(self, tmp):
        self.tmp = tmp
        self.n = 0

    def fresh(self):
        self.n += 1
        a = os.path.join(self.tmp, f"A{self.n}.bdd")
        b = os.path.join(self.tmp, f"B{self.n}.bdd")
        shutil.copyfile(os.path.join(DIST, "media", "os.bdd"), a)
        shutil.copyfile(os.path.join(DIST, "media", "utils.bdd"), b)
        return a, b


def new_machine(discs):
    a, b = discs.fresh()
    return spike_web.WebMachine(os.path.join(DIST, "media", "bcos.b81"), a, b)


def session(discs):
    m = new_machine(discs)
    boot = m.run_until_wait(FIXED_SLICE)
    m.type_keys("ls\r")
    ls = m.run_until_wait(FIXED_SLICE)
    return m, boot, ls


def phase(state, instr, seconds):
    ms = seconds * 1000
    return {"state": spike_web.STATE_NAMES[state], "instructions": instr, "ms": ms,
            "instr_per_s": round(instr / seconds)}


def console_counts(src_dir, discs):
    """Instruction counts of a ScriptedEnvironment ('console headless') run at both prompts."""
    bc64_main = sys.modules["bc64_main"]
    from bc64 import bc64_env
    a, b = discs.fresh()
    counter = {"n": 0, "first_prompt": None}

    class CountingEnv(bc64_env.ScriptedEnvironment):
        def get_char(self):
            if counter["first_prompt"] is None:
                counter["first_prompt"] = counter["n"]
            return super().get_char()

        def write_char(self, byte):
            self.out.append(byte & 0xff)

    env = CountingEnv(debug=False, disk_a=a, disk_b=b, input_source=io.BytesIO(b"ls\n"))
    env.out = bytearray()
    computer = bc64_main.Bc64(env, False)
    bc64_main.import_rom(os.path.join(DIST, "media", "bcos.b81"), env, computer.mem)
    computer.write_top_kil()
    cpu = computer.cpu
    cpu.inc_pc(0)
    try:
        while not cpu.kill:
            cpu.run_next_opcode()
            counter["n"] += 1
    except bc64_env.EndOfInput:
        pass
    return {"boot": counter["first_prompt"], "ls": counter["n"] - counter["first_prompt"],
            "output": bytes(env.out)}


def step_overhead(discs):
    def noop(n):
        return 0
    reps = 20000
    t0 = time.perf_counter()
    for _ in range(reps):
        noop(1)
    noop_us = (time.perf_counter() - t0) * 1e6 / reps
    m = new_machine(discs)
    m.run_until_wait(FIXED_SLICE)   # boot is only ~53k instructions: measure during ls (~238k)
    m.type_keys("ls\r")
    res = {"noop_call_us": noop_us}
    for n, reps in STEP_PLAN:
        i0 = m.instructions
        t0 = time.perf_counter()
        for _ in range(reps):
            if m.step(n) != RUNNING:
                raise RuntimeError("machine left RUNNING during the step benchmark")
        us = (time.perf_counter() - t0) * 1e6
        res[f"n{n}"] = {"reps": reps, "us_per_call": us / reps, "us_per_instr": us / (m.instructions - i0)}
    # fixed cost of one slice = step(0): no instruction runs, only the slice set-up/tear-down
    reps = 20000
    t0 = time.perf_counter()
    for _ in range(reps):
        m.step(0)
    c = (time.perf_counter() - t0) * 1e6 / reps
    res.update(n0_us_per_call=c, fixed_cost_us=c, share_at_5000=c / res["n5000"]["us_per_call"])
    return res


def machine_notes():
    notes = {"nproc": os.cpu_count(), "python": platform.python_version(),
             "platform": platform.platform()}
    try:
        notes["loadavg"] = os.getloadavg()
    except OSError:
        pass
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    notes["cpu"] = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    return notes


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", help="write the result JSON here")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args(argv)
    spike_web.load(SRC)
    with open(os.path.join(DIST, "reference.out"), "rb") as f:
        reference = f.read()
    result = {"engine": "native CPython", "python_version": platform.python_version(),
              "load_ms": 0, "fixed_slice": FIXED_SLICE, "machine": machine_notes()}
    with tempfile.TemporaryDirectory() as tmp:
        discs = Discs(tmp)
        runs = []
        keep = None
        for r in range(args.repeats):
            m, boot, ls = session(discs)
            runs.append((m, phase(*boot), phase(*ls)))
            if r == 0:
                keep = m
        bms = statistics.median(b["ms"] for _, b, _ in runs)
        lms = statistics.median(l["ms"] for _, _, l in runs)
        b0, l0 = runs[0][1], runs[0][2]
        result["boot"] = {"instructions": b0["instructions"], "ms": bms, "state": b0["state"],
                          "instr_per_s": round(b0["instructions"] / (bms / 1000))}
        result["ls"] = {"instructions": l0["instructions"], "ms": lms, "state": l0["state"],
                        "instr_per_s": round(l0["instructions"] / (lms / 1000))}
        result["runs"] = [{"boot_ms": b["ms"], "ls_ms": l["ms"], "boot_instr": b["instructions"],
                           "ls_instr": l["instructions"]} for _, b, l in runs]
        result["equality"] = compare(bytes(keep.output), reference)
        result["equality"]["all_runs_same"] = all(compare(bytes(m.output), reference)["pass"]
                                                  for m, _, _ in runs)
        cc = console_counts(SRC, discs)
        result["console_counts"] = {"boot": cc["boot"], "ls": cc["ls"],
                                    "output_equals_reference": cc["output"] == reference,
                                    "counts_equal_spike": cc["boot"] == b0["instructions"]
                                    and cc["ls"] == l0["instructions"]}
        result["step_overhead"] = step_overhead(discs)
        before = keep.instructions
        ni_reps = 10000
        result["need_input"] = {
            "reps": ni_reps,
            "step_in_python_us": spike_web.need_input_cost(keep, ni_reps) * 1e6,
            "raise_rewind_only_us": spike_web.raise_rewind_cost(keep, 100000) * 1e6,
        }
        result["need_input"]["state_unchanged"] = keep.instructions == before and not keep.drain()
        result["timezone"] = {"python_default": spike_web.tz_facts()}
    text = json.dumps(result, indent=2)
    print(text)
    eq = result["equality"]
    print("EQUALITY", "PASS" if eq["pass"] and eq["all_runs_same"] else
          f"FAIL first difference at byte {eq['first_difference']}")
    print("COUNTS", "PASS" if result["console_counts"]["counts_equal_spike"] else "FAIL")
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w") as f:
            f.write(text + "\n")
    return 0 if eq["pass"] and result["console_counts"]["counts_equal_spike"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
