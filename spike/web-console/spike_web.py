"""Spike (#263): bc64 machine driven in slices, for Pyodide and native CPython.

Throwaway code. Models design sections 3.2/3.3 of docs/analysis/09-web-console.md:
- NeedInput (BaseException) ends a slice when the keyboard has no key queued;
- the PC is rewound by one byte (op_IN did inc_pc(1) before calling the keyboard);
- printer bytes are collected and drained per slice.

The slice loop is a copy of Bc64.run(max_instructions) that keeps the executed
instruction count (Bc64.run does not return it), so instr/s can be measured.

In src/, `import bc64` finds the package bc64/, so bc64.py is loaded from its
file location under the module name `bc64_main`.
"""
import importlib.util
import os
import re
import sys
import time

RUNNING, WAIT, HALTED = 0, 1, 2
STATE_NAMES = {RUNNING: "running", WAIT: "wait", HALTED: "halted"}

_bc64_main = None
_bc64_env = None


def load(src_dir):
    """Make bc64.py (as bc64_main) and the bc64 package importable from src_dir."""
    global _bc64_main, _bc64_env
    if _bc64_main is not None:
        return _bc64_main
    src_dir = os.path.abspath(src_dir)
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    spec = importlib.util.spec_from_file_location("bc64_main", os.path.join(src_dir, "bc64.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules["bc64_main"] = module
    spec.loader.exec_module(module)
    from bc64 import bc64_env
    _bc64_main = module
    _bc64_env = bc64_env
    return module


class NeedInput(BaseException):
    """No key queued. BaseException: Bc8183.run_next_opcode catches Exception and prints a dump."""


def make_environment_class():
    Environment = _bc64_env.Environment

    class WebEnvironment(Environment):
        DISK_PROMPT = re.compile(r"^Disk ([AB]) name:$")

        def __init__(self, disk_a, disk_b):
            super().__init__(debug=False)
            self.disks = {"A": disk_a, "B": disk_b}
            self.keys = bytearray()
            self.out = bytearray()

        def get_char(self):
            if not self.keys:
                raise NeedInput()
            value = self.keys[0]
            del self.keys[0]
            return chr(value)

        def get_string(self, prompt):
            # answered like ScriptedEnvironment; the media switch is #276
            match = WebEnvironment.DISK_PROMPT.match(prompt)
            if match and self.disks[match.group(1)] is not None:
                return self.disks[match.group(1)]
            raise AssertionError("unexpected prompt: " + prompt)

        def write_char(self, byte):
            self.out.append(byte & 0xff)

        def log(self, msg):
            pass

    return WebEnvironment


class WebMachine:
    def __init__(self, rom_path, disk_a, disk_b):
        self.env = make_environment_class()(disk_a, disk_b)
        self.computer = _bc64_main.Bc64(self.env, False)
        _bc64_main.import_rom(rom_path, self.env, self.computer.mem)
        self.computer.write_top_kil()
        self.instructions = 0       # total executed (an IN that raised NeedInput is not counted)
        self.last_count = 0
        self.state = RUNNING
        self.output = bytearray()   # whole session, for the equality check

    def step(self, max_instructions):
        """Run one slice of at most max_instructions. Returns RUNNING, WAIT or HALTED."""
        cpu = self.computer.cpu
        count = 0
        state = RUNNING
        try:
            cpu.inc_pc(0)
            cpu.print_context()
            while not cpu.kill:
                if count >= max_instructions:
                    break
                cpu.run_next_opcode()
                count += 1
            else:
                state = HALTED
        except NeedInput:
            cpu.pc.inc(-1)          # op_IN advanced PC by 1 before calling the keyboard
            state = WAIT
        finally:
            cpu.flush_debug()
        self.instructions += count
        self.last_count = count
        self.state = state
        return state

    def type_keys(self, data):
        if isinstance(data, str):
            data = data.encode("latin-1")
        self.env.keys.extend(bytes(data))

    def drain(self):
        """Printer bytes since the last drain."""
        out = bytes(self.env.out)
        self.env.out.clear()
        self.output.extend(out)
        return out

    def run_until_wait(self, slice_size, clock=time.perf_counter):
        """Python-side loop (native baseline). Returns (state, instructions, seconds)."""
        start_instr = self.instructions
        t0 = clock()
        state = RUNNING
        while state == RUNNING:
            state = self.step(slice_size)
            self.drain()
        return state, self.instructions - start_instr, clock() - t0


def need_input_cost(machine, repetitions):
    """Python-only cost of a step() that raises NeedInput at once and rewinds. Seconds per call."""
    assert machine.state == WAIT and not machine.env.keys
    t0 = time.perf_counter()
    for _ in range(repetitions):
        machine.step(5000)
    elapsed = time.perf_counter() - t0
    assert machine.state == WAIT
    return elapsed / repetitions


def raise_rewind_cost(machine, repetitions):
    """Bare raise NeedInput + catch + pc rewind (no slice setup). Seconds per call."""
    pc = machine.computer.cpu.pc
    t0 = time.perf_counter()
    for _ in range(repetitions):
        try:
            raise NeedInput()
        except NeedInput:
            pc.inc(-1)
            pc.inc(1)
    return (time.perf_counter() - t0) / repetitions


def tz_facts():
    import datetime
    now = datetime.datetime.now()
    utc = datetime.datetime.now(datetime.timezone.utc)
    local = now.astimezone()
    return {
        "datetime_now": now.isoformat(timespec="seconds"),
        "utc_now": utc.isoformat(timespec="seconds"),
        "tzname": list(time.tzname),
        "timezone_s": time.timezone,
        "utcoffset_min": int(local.utcoffset().total_seconds() // 60),
        "TZ_env": os.environ.get("TZ"),
        "clock_hour": now.hour,
    }


def tz_try_fix(tz_value):
    """Set TZ + time.tzset() and report the facts again."""
    os.environ["TZ"] = tz_value
    if hasattr(time, "tzset"):
        time.tzset()
    facts = tz_facts()
    facts["tzset_available"] = hasattr(time, "tzset")
    return facts
