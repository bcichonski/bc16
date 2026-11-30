# Progress — 122 Libraries: move the assembly routines with a B header into .basm modules

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Flat `bc` loads `#link`ed `.basm` modules | — | High | Done | opus, started 15:14Z, finished 15:19Z; test-guard PASS; unit PASS, happy PASS (agent), code_size --check +0 |
| T2 | Move the 30 routines into 8 modules; build their objects | T1 | Medium | Done | sonnet, started 15:20Z, finished 15:28Z; test-guard PASS; unit PASS except expected bc_obj helloworld link (T3); happy+changed PASS (agent); sizes +0; bdosh.h BCOSMETA_BDOSCALLNO 55 -> 0x37 (asm rejects decimal) |
| T3 | Object-mode links, guards, sizes, tooling | T2 | Medium | Done | sonnet, started 15:28Z, paused by usage limit, resumed, finished 19:05Z; test-guard PASS (allow: 3 listed); unit PASS; happy+changed+compiler area PASS (agent; 1 xfail = baseline test_e2e_bcos tape) |
| T4 | Docs and decision C14 | T2 | Low | Done | haiku, started 15:28Z, finished 15:31Z; wave barrier PASS with T3 |
