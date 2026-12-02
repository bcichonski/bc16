# Progress — 129 Discs: development disc and assembler disc

Plan revision: A3

Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Rename library `bdostools` → `bdostls` | — | Medium | Done | sonnet, wave 1; BASM.PRG 32371 B; test-guard PASS (base 3a4a818: wave snapshot tree was pruned) |
| T2 | `ftool mkdisc`: `kind=text` and free-sector report | — | Medium | Done | sonnet, wave 1; rework r1 (summary via env.log, G11) done; wave 1 verify PASS (unit + quick e2e 164 OK) |
| T3 | Dev disc, asm-disc headers, work disc in `makedisc` | T1, T2 | Medium | Done | A1 sonnet wave 4 Done (work.bdd 832 free, test_e2e_dev_work passes; guard PASS);  sonnet, wave 2; guard PASS; verify PASS (unit + quick e2e 173 OK); dev 392 / asm 270 free; reset by A1 |
| T4 | e2e: tools on A work on files on B; BASM reads a header from A | T3, T7 | Medium | Done | A3 sonnet wave 6 (modules unchanged, basm module renamed test_e2e_basm_disc_headers; 21.6 s; quick e2e 179 OK; guard PASS);  sonnet, wave 3; test_e2e_basm_dev_headers passes (14.4 s); test_e2e_dev_work written, fails until A1; reset by A1 |
| T5 | Docs: README/release notes, reference docs, decision D16 | T3, T6, T7 | Low | Done | A1/A2/A3 rework haiku wave 7, unit PASS;  haiku, wave 3; unit PASS; reset by A1 |
| T6 | Release zip ships `dev.bdd`, `asm.bdd`, `work.bdd` | T7 | Low | Done | added by A2; haiku wave 6; release suite 98 OK; guard PASS |
| T7 | Rename discs: `asm.bdd` → `basm.bdd`, `dev.bdd` → `bcc.bdd` | T3 | Medium | Done | added by A3; sonnet wave 5; guard PASS (name-only edits); verify: unit + quick e2e 179 OK (agent run, same commands) |
