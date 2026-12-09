# Amendment requests — #257

## A1 — 2026-12-09 — requested by orchestrator (resume after owner decision)
missing-fact — T1 (host bc join) is already on master: #260 / PR #262 (a85dc29, decision C30) joins adjacent literals in host bc (grammar `conststring`, `bc.py tokenize join_or_add`), across blank/comment/#define lines, joined literal ≤ 254 B (D17) — probe: `P <- "abc"` / `"def";` compiles to `.db 'abcdef', 0x00`
missing-fact — T2 (BC64 join) is already on master, but in BCC's lexer (`bcc.b`, `BCC_JBUF` 0xf952), not in BCC2: `.TOK` carries one joined STR, so BCC2 and BCC3 stay unchanged — evidence: commit 0b318e5, `src/tests/test_e2e_bcc64_bcc_join.py`
task-change — since T1/T2 shipped before this story, every build output (incl. BCC2.PRG and BCC.PRG) must be byte-identical to master a85dc29; Decision 6 / §5.2 still name BCC2.PRG as the one output allowed to change
missing-fact — master a85dc29 counts: 765 lines over 80 in 26 files, unchanged in total since ca0d274 (bcc.b 8, bcc.h 26 after #260)
