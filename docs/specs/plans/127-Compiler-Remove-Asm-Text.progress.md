# Progress — 127 Compiler: asm "…" text only behind --asm-extensions

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `--asm-extensions` flag and the compile error | — | Medium | Done | sonnet, started 12:04, finished 12:08; guard PASS; unit PASS; e2e quick: only test_e2e_return fails (return_prog.b text asm = T2 scope, expected) |
| T2 | Remaining sources to B 1.4 | T1 | Medium | Done | sonnet, started 12:11, finished 12:19; bytes identical (declarations/stdmemtest/strings), code_size rows appended x3; guard PASS (wave + story base) |
| T3 | Docs: B 1.4 and the decision record | T1 | Low | Done | haiku, started 12:11, finished 12:12 (docs: 03, 07, 08, design-decisions C18, src/bc/CLAUDE.md) |
