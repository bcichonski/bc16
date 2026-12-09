# Amendment requests — #257

## A1 — 2026-12-09 — requested by orchestrator (resume after owner decision)
missing-fact — T1 (host bc join) is already on master: #260 / PR #262 (a85dc29, decision C30) joins adjacent literals in host bc (grammar `conststring`, `bc.py tokenize join_or_add`), across blank/comment/#define lines, joined literal ≤ 254 B (D17) — probe: `P <- "abc"` / `"def";` compiles to `.db 'abcdef', 0x00`
missing-fact — T2 (BC64 join) is already on master, but in BCC's lexer (`bcc.b`, `BCC_JBUF` 0xf952), not in BCC2: `.TOK` carries one joined STR, so BCC2 and BCC3 stay unchanged — evidence: commit 0b318e5, `src/tests/test_e2e_bcc64_bcc_join.py`
task-change — since T1/T2 shipped before this story, every build output (incl. BCC2.PRG and BCC.PRG) must be byte-identical to master a85dc29; Decision 6 / §5.2 still name BCC2.PRG as the one output allowed to change
missing-fact — master a85dc29 counts: 765 lines over 80 in 26 files, unchanged in total since ca0d274 (bcc.b 8, bcc.h 26 after #260)

## A2 — 2026-12-09 — requested by T4
wrong-fact / missing-task — Decision 3 is infeasible for `bdio_new_fdesc` (`src/bdos/bdio.b`, prototype `src/bdos/bdio.h`): 10 parameters on one line; even with 1-character function and parameter names the header is 86 characters, and host `bc` `function_params` (`variable_declaration.sep_by(comma)` in `src/bc/bc_grammar.py`) allows no line break inside a parameter list — evidence: T4 agent's count, grammar line `function_params = variable_declaration.sep_by(comma)`; BCC2's token reader skips LINE/FILE markers between any tokens (`bcc2.b`, `while((code = BCC2_T_LINE) || (code = BCC2_T_FILE))`), so the BC64 side already reads a wrapped header

## A3 — 2026-12-09 — requested by owner (mid-run message)
task-change — owner: "10 parameters should be enough if it is not, then alter the code, simulate a struct and send all parameters somewhere into memory and read them from there" — no compiler change (T9 dropped); `bdio_new_fdesc` gets its values through a struct-like block in memory and its header fits on one line; BDOS.SYS bytes change (listed in the PR)

## A4 — 2026-12-09 — requested by verification of wave 1 (T6)
test-conflict — `src/tests/test_basm2_forms.py` `table()` reads the `basm2_form` table from the source text with the regex `P <- "([^"]*)" \+ \(\(?index( - \d+)?\)? \* 10\);`, i.e. one literal per branch on one line; T6's reflow (AC 1, Decision: tables as adjacent literals, C30) writes each branch as several adjacent literals over lines, so both `test_every_form_has_its_layout_at_its_id` and `test_mv_follows_the_forms_and_every_entry_fits` fail with "the form table of basm2_form was not found in basm2.b" — the table bytes are unchanged (bytecheck IDENTICAL); only the helper's parsing of the source layout must learn to join adjacent pieces, the assertions stay as they are
