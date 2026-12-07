# Progress — 131 Compiler --ir writes the .IR stack-machine IR

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Op layer: bc_ir.py op table + templates; bc_ast.py codegen through ops, output byte-identical | — | High | Done | opus, started 09:34, finished 09:55 UTC; guard PASS, unit PASS, quick e2e PASS (agent); no ops added; PUSH/POPD take an indent arg (not in IR) |
| T2 | .IR encoder/decoder, writer from a compile, bc --ir CLI, --dump | T1 | Medium | Done | sonnet, started 09:58, finished 10:12 UTC; guard PASS, unit PASS; SYMA numbering continues after SYMs, separate namespace |
| T3 | Expander (IR → object .basm) and the corpus .o-identity test (AC1) | T2 | High | Done | opus, started 10:13, finished 10:20 UTC; guard PASS (retry, virtiofs), unit PASS; 17/17 corpus .o identical (~5 s); object_basm split into shared object_declarations/object_section/object_entry_text |
| T4 | Docs: 03-compiler section, C27, doc 07 errata, src/bc/CLAUDE.md, .gitignore | T3 | Medium | Done | sonnet, started 10:19, finished 10:23 UTC; guard PASS, unit PASS; no code changes |
