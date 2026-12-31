# Amendment requests — #40

## A1 — 2026-12-31 — requested by T5

- missing-task — T5's Definition of Done asks for rows appended by `python3 scripts/code_size.py --record`, but the tool cannot record on any tree — `prg/bdos128: linked image not measured: [Errno 2] No such file or directory: .../src/build/bdos128/bdos128.map`, then `not recording: 1 program(s) failed to build`, exit 1. The same failure occurs on a clean export of origin/master d5c4432, so it predates #40. `measure_image` (scripts/code_size.py:131) reads the org from a blink map beside the image, and the composed bdos128.prg has none (src/bdos128.py). No open issue covers it. The sizes.md comparison of T5 was measured from the built files and is done.
