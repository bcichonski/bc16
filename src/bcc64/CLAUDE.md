# bcc64 (the BC64 toolchain written in B)

Reference: `docs/06-bcc64.md`. Decision C12 in `docs/specs/memory/design-decisions.md`.

This folder holds the B sources of the tools that will run on the BC64 itself: the assembler BASM (#119), and later the
linker BLINK and the compiler BCC (`docs/analysis/08-self-hosted-roadmap.md`). They are **not part of bdos**. They are
ordinary bdos programs, and they include the bdos libraries (`std.b`, `bdosh.b`, …) from `src/bdos/`. Nothing in
`src/bdos/` may include a file from here.

## Shared modules

`rdr.b` (line reader), `pre.b` (preprocessor) and `bofw.b` (BOF v1 object writer) are include libraries. Include them after
`std.b` and `bdosh.b`, and include `rdr.b` before `pre.b`.
- Each `X.b` starts with `#include X.h`, and every `#define` and prototype is in the header (`src/tests/test_bcc64_headers.py`).
- They have no globals and no fixed addresses: the caller provides the context blocks (`X_CTX_LEN`).
- Function names start with `rdr_`, `pre_` or `bofw_`, and must not clash with a bdos library function (the build fails on a duplicate).

## Tests and size

- The e2e tests are the area `bcc64`: `src/tests/test_e2e_shared_modules.py`, with programs and goldens in
  `src/bc64/testdata/e2e/shared_modules_*`. A test copies `src/bdos/*.b|h` and `src/bcc64/*.b|h` into one temp folder and
  compiles there.
- Code size: `python3 scripts/code_size.py` measures each module (`module/rdr`, `module/pre`, `module/bofw` rows in
  `src/bc/code_size.csv`).
- A single `.PRG` is at most 32,640 bytes (255 sectors), and B code costs about 27–30 bytes per code line here.
  Measure before adding.
