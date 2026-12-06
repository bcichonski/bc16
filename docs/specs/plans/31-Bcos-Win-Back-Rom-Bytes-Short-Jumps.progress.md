# Progress — 31 bcOS: win back ROM bytes (short jumps, shared error strings)

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Short jumps in `bcos.basm` + layout test | — | Medium | Done | sonnet, started 09:59 UTC, finished 10:01 UTC; user_mem 0x0d6a→0x0d3e (−44 B); test-guard PASS; verify.sh UNSUPPORTED → verifier (haiku, unit) PASS |
| T2 | Shared message text where it saves bytes | T1 | Medium | Done | sonnet, started 10:02 UTC, finished 10:12 UTC; recorder prefix shared −6 B (load-error sharing net 0, skipped); user_mem 0x0d38; test-guard PASS; unit PASS |
| T3 | Regenerate bcOS goldens + monitor/system check | T1, T2 | Medium | Done | sonnet, started 10:12 UTC, finished 10:15 UTC; 5 goldens regenerated (banner + 0000 dump line incl. stub operand of os_init, accepted: size kept), monitor + disc sessions OK, D5 clean, map check OK; test-guard PASS; e2e bcos + unit PASS |
| T4 | Docs: new end address and headroom | T1, T2 | Low | Done | haiku, started 10:12 UTC, finished 10:14 UTC; 10 docs updated (also docs/analysis/02-assembler.md: stated 21 bytes left) |
| T5 | Drop the duplicate layout test after #30 (A1) | T4 | Low | Done | haiku, started 10:20 UTC, finished 10:21 UTC; added by A1; layout test removed, analysis doc cites #30 asserts; wave guard flagged the deletion (file came from this branch's WIP commit, intended by T5) — guard vs base_ref 4c72105 PASS; assembler suite 530 OK |
