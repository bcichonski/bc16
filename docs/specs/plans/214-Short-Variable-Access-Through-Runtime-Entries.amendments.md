# Amendments — #214

## A1 — 2026-12-04 — requested by owner (mid-run note)

- contradiction — D1 entry shape: replace "`mov a, k` + `jrx` tail jump" by "`mov a, k` followed by an inlined copy of the shared routine's body", so a short access executes no extra instruction (speed budget, C20) — owner: "we replace it by call, where first instruction is to move offset and then access inlined".

## A2 — 2026-12-04 — requested by T2

- test-conflict — src/bc/tests/bc_runtime_loader_tests.py::PreambleTests::test_every_fragment_label_has_a_global_except_the_metacall_def — pins `len(globals_) == 38`; 52 new globals by design (AC 1). The plan named `test_known_dependencies`, which pins no count.
- test-conflict — src/bc/tests/bc_runtime_tests.py::RuntimeFragmentTests::test_dependency_closure_is_emitted — asserts a kept fragment starts with `stackvar`; `byte x` at −1 now uses vs8_m1/vg8_m1 + stackoffsclc8 only (A1: an entry doesn't depend on its shared routine).
- test-conflict — src/bc/tests/bc_obj_tests.py::ObjTests::test_referenced_runtime_labels_are_extern — expects extern `stackvar8st16`; all of MAIN's word stores are in the set now, so the extern is a `vs16_*` entry.
- test-conflict — src/bc64/testdata/e2e/toolchain_run.golden.txt (test_e2e_toolchain) — flat toolchain_prog grows 675 → 773 B (≈40 accesses over 15 entries, each below break-even, §5.3) and crosses a loader boundary: one more unmasked progress dot. Regenerate only.

## A3 — 2026-12-04 — requested by verification round 1 (full-suite gate)

- wrong-fact — D2 cap "≤ 64 entries" and R2 — `test_e2e_bcc64_blink_bdos` fails: BLINK on the BC64 stops with `blink: error: too many relative jumps` linking BDOS.SYS (BLINK stores every section and every cross-section relative fix of runtime.o, used or not; 52 entries add 52 sections (BDOS.SYS link had 121 of 170 at #105) and ~80 stored `clr` fixes of 6 B in BL_REFS (2,400 B, 74 % before)). The cap must come from BLINK's tables for the BDOS.SYS link, not a fixed 64.
- contradiction — D1/D4 "same instructions as the shared routine body": an entry's calls to other sections may be absolute `cal` instead of `clr` (same 3 B, same one instruction) so BLINK stores only a 2-B reference, not a 6-B relative fix.

## A4 — 2026-12-04 — requested by owner (mid-run)

- contradiction — D2 BLINK cap: owner "we still must have a space for big programs in linker tables, we must keep free space there"; chose an **80 %** limit (not 85 %) for the BDOS.SYS link's fill of every BLINK table. Full set comes with #220 (linker-provided entries, no table cost).

## A5 — 2026-12-04 — requested by owner (mid-run)

- missing-task — owner: "try to ship 6-8 [entries], also check if we can relocate something to increase the table size". At 80 % only 2 entries fit (BL_REFS binds: 74 % on master, every B function references several entry names). BLINK's code shrank 27,217 → ~22.8 KB (#211/#214), so ~4 KB below `#heap 0xce00` is free: move `#heap` and BLINK's table base down and give the space to BL_REFS, then ship 8 entries with every table ≤ 80 % for the BDOS.SYS link.

## A6 — 2026-12-04 — requested by T4

- contradiction — D2 "every table ≤ 80 %" vs T4 "only BL_REFS grows": the D2 8-entry set (gt16 [-2,-2], gt8 [-1,-1], st16 [0,2], st8 [0,2]) needs BL_SYMS 392/480 B = 82 %. Proposal: X = 0x200; BL_SYMS 480 → 512 B (77 %), BL_REFS 2,400 → 2,880 B (73 %); BL_REFSEND, BL_NAMES and the CPU stack stay.
