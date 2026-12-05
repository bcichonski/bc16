# Progress — 160 Assembler: cal af, jmp t, af and jrx t, af are rejected

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Host assembler: reject a:f and non-pairs in cal, jmp, jrx; docs and A16 | — | Medium | Done | sonnet, started 15:26, finished 15:45 UTC; test-guard PASS; unit + quick e2e pass (agent); 90 build outputs byte-identical |
| T2 | BASM: same rule in the pass-1 form table; e2e test | T1 | Medium | Done | sonnet, started 15:47, finished 16:03 UTC; test-guard PASS; unit + quick + bcc64 area e2e pass (agent); BASM.PRG +146 B (24,524) |
