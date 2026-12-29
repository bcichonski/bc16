"""Test-only bc64.py launcher. Log each FDD read as a linear sector and DMA address."""
import os
import runpy
import sys
from contextlib import redirect_stderr

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)

from bc64.bc64_io import FloppyDriveV1  # noqa: E402

original_read = FloppyDriveV1.read_sector


def read_sector(self, handle, name):
    print(self.track * self.SECTORS + self.sector, self.dmaaddr, file=reads)
    return original_read(self, handle, name)


if __name__ == "__main__":
    FloppyDriveV1.read_sector = read_sector
    path = os.environ["BC64_TEST_FDD_READS"]
    # run_session returns only printer output. Keep the CPU stop diagnostic too.
    with open(path, "w", encoding="ascii") as reads, open(path + ".stderr", "w", encoding="utf-8") as errors:
        with redirect_stderr(errors):
            runpy.run_path(os.path.join(SRC, "bc64.py"), run_name="__main__")
