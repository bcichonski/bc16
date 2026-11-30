# Amendments — 118 Shared B modules RDR PRE BOFW

## A1 — 2026-11-30 — requested by owner (mid-run message)

- contradiction — D-6 keeps `bof.read_records` rejecting bytes after `END` and has the e2e test cut the BC64 sector padding; the owner said "ignore bytes after the end": BOF readers (`bof.read_records`, so `bc81asmc --dump` and `blink.py`) stop at `END` and ignore whatever follows — evidence: owner message 2026-11-30; `src/bof.py` read_records raises 'data after END record'; a BC64 file is whole sectors (zero padding after END).
- test-conflict — `src/tests/test_bof.py :: BofReaderTests.test_data_after_end` asserts a trailing byte is rejected; under the owner's rule it is accepted and ignored — evidence: same message; test_bof.py line ~382.
- missing-task — a task to change the reader (bof.py), its docs (G15 note, docs/02-assembler.md object-file section) before BOFW's test relies on it.

## A2 — 2026-11-30 — requested by owner (after the PR was opened)

- wrong-fact — the modules are not part of bdos: "put all things related to the b compiler on bc64 into /src/bcc folder not /bdos". `src/bcc` is the existing compile script, so the owner chose `src/bcc64/` — evidence: owner messages 2026-11-30.
- missing-task — "make new area for tests for bcc" / "test area also bcc64": a new e2e area `bcc64` for the module tests — evidence: owner messages 2026-11-30.
