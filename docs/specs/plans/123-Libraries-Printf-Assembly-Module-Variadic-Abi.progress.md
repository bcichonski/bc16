# Progress — 123 Libraries: printf as an assembly module following the variadic ABI

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `printf` as `F_printf` in `stdioa.basm`, reading by the variadic rule | — | High | Done | opus, started 19:40Z, finished 19:50Z; guard PASS; unit PASS except test_bdos_modules table (T2); stdio.h directive defines → hex (bc pastes define text into flat basm, assembler has no char immediates); printf users −117 B |
| T2 | Tests: directive e2e test, module guard, area registration | T1 | Medium | Done | sonnet, started 19:58Z, finished 20:02Z; guard PASS; unit+happy+test_e2e_printf PASS (~2 s) |
| T3 | Docs | T1 | Low | Done | haiku, started 19:58Z, finished 19:59Z; docs only |
