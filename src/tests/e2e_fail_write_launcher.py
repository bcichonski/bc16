"""Test-only launcher of bc64.py: the host write of one chosen disc sector fails (short write).

Not part of the shipped emulator. Environment variable BC64_TEST_FAIL_SECTOR holds the linear sector
(track * 16 + sector) whose host write returns 0 bytes written once; every other write is unchanged.
Used by e2e tests through e2e_harness.run_session(launcher=...). Run from any directory.
"""
import os
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)

import importlib.util  # noqa: E402
from bc64 import bc64_env  # noqa: E402

# bc64.py is a script beside the bc64 package: load it by path
spec = importlib.util.spec_from_file_location("bc64_main", os.path.join(SRC, "bc64.py"))
bc64_main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc64_main)

SECTOR_SIZE = 128
FAIL_AT = int(os.environ["BC64_TEST_FAIL_SECTOR"]) * SECTOR_SIZE
position = {}
failed = []

original_move = bc64_env.Environment.move_file_handle
original_write = bc64_env.Environment.write_bytes


def move_file_handle(self, handle, position_):
    position[id(handle)] = position_
    original_move(self, handle, position_)


def write_bytes(self, handle, data):
    if position.get(id(handle)) == FAIL_AT and not failed:
        failed.append(True)
        return 0
    return original_write(self, handle, data)


bc64_env.Environment.move_file_handle = move_file_handle
bc64_env.Environment.write_bytes = write_bytes

if __name__ == "__main__":
    sys.exit(bc64_main.main(sys.argv))
