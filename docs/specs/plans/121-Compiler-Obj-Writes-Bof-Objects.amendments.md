# Amendment requests — #121 Compiler --obj writes BOF objects

## A1 — 2026-11-30 — requested by owner (mid-run, via side-agent note)

missing-requirement — In object mode, functions from `#include`d `.b` libraries must not be exported: only functions defined in the main source file are global `F_name`; functions pulled in by `#include X.b` get their own sections with local labels (a module-private copy, like a flat program today; blink's per-section DCE drops unused ones) — evidence: plan D3 exports every function incl. included libraries, so two modules that both `#include std.b` fail in blink with "duplicate symbol" (src/blink.py:317-319, only globals must be unique). Owner chose this ("go with A") over compiling libraries as separate objects, which goes to #126 (roadmap step 44).
missing-test — The D7 two-module e2e program must have both modules `#include` the same `.b` libraries (e.g. std.b, stdio.b) and call the same library function, so the duplicate-symbol case is covered — evidence: owner request; D7 as written avoids shared includes.

## A2 — 2026-11-30 — requested by T2

missing-task — bc81asmc identifiers must allow a leading `_` so `.extern __end` / `.extern __heap` (linker symbols, G17) can be referenced — evidence: `src/bc81asmc/bc81asmc_grammar.py:40` `ident = letter + ...`; `bc --obj bdos/helloworld.b` → `helloworld.obj.basm:7:1: error: syntax error: unexpected '.extern'`.

## A3 — 2026-11-30 — requested by owner (after PR review, via side-agent note)

wrong-fact — D5's fallback (no `#heap` → the literal default heap 0x3000) puts a linked program's heap inside bdos (0x0f00–0x5d00) when blink places it at 0x6000; owner: "make missing #heap an error" — in `--obj` mode, a module that defines `main` without a `#heap` line is a compile error naming `#heap`; modules without `main` need none — evidence: `src/bc/bc.py` `heapSegment = 0x3000`, `bc_ast.Context.object_entry` else-branch; CLAUDE.md memory map (bdos 0x0f00, user programs 0x6000).
