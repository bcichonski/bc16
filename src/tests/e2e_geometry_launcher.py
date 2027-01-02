"""Run the real emulator with the geometry of the test build."""
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    src = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(src))
    sys.argv.extend(["--floppy-geometry", "80x32"])
    runpy.run_path(str(src / "bc64.py"), run_name="__main__")
