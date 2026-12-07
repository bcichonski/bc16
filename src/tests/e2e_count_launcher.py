"""Test-only launcher of bc64.py: counts the instructions of the run.

Not part of the shipped emulator. The environment variable BC64_TEST_COUNT_FILE names a file that receives the
number of executed instructions (decimal text) when the run ends. Used by e2e tests through
e2e_harness.run_session(launcher=..., extra_env=...) to measure a program's share of a session (#107 D6).
"""
import importlib.util
import os
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)

spec = importlib.util.spec_from_file_location("bc64_main", os.path.join(SRC, "bc64.py"))
bc64_main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc64_main)

count = [0]
original_run = bc64_main.Bc64.run


def run(self, max_instructions=None):
    cpu = self.cpu
    original_next = cpu.run_next_opcode

    def counting_next():
        count[0] += 1
        original_next()

    cpu.run_next_opcode = counting_next
    return original_run(self, max_instructions if max_instructions is not None else 1 << 62)


bc64_main.Bc64.run = run

if __name__ == "__main__":
    try:
        code = bc64_main.main(sys.argv)
    finally:
        with open(os.environ["BC64_TEST_COUNT_FILE"], "w") as handle:
            handle.write(str(count[0]))
    sys.exit(code)
