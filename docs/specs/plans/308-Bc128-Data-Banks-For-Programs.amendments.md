# Amendment requests — #308

## A1 — 2026-12-31 — requested by owner

- OWNER DECISION (in session, 2026-12-31): "I think lib should be only about swaps, no need to do checks, let's leave it to the programmers coding each tool / bdos". The library only swaps banks. bank_map does no checking: no slot check, no bank check, no B-stack-head comparison, no refusal result. The rules become the programmer's responsibility and are documented (F2, F6). This overrides Decisions 2 and 3, the refusal table of 2.4, BANK_REFUSED (and BANK_OK if nothing needs it), and the refusal items of T1's DoD and tests.
- Consequence to judge: the deviation "slot 1 refused for disc programs" no longer exists; bank_map maps slot 1 or 2 for any caller, and the docs must say that a disc program that maps slot 1 removes its own running code.
- Consequence to judge: T1's code and tests already exist in the worktree in the checked form (bank.h, bank.b, banka.basm, test_bank.py, test_e2e_bank.py). T1 is to be reworked to the simple form; T2 and T3 (TextEd, docs, D26) must not rely on a refusal result.
- OWNER REQUEST (in session, 2026-12-31): "while adapting texted to use memory banks enhance its md doc with new memory map including banks". TextEd's documentation is its part of docs/05-bdos.md (there is no separate TextEd file). Add a TextEd memory map there: every address range of the running program (image, runtime, B stack, window, heap, common area) and what banks 4, 5 and 6 hold, including line records, references and the free list, and which range changes with the mapping.

## A2 — 2026-12-31 — requested by verifier

- SPEC wrong-fact — the plan says TextEd loads EVERY TextEd file that bdos can store (1.1 End state, 2.4 results, T2 Goal). Counterexample found by review: 6,400 records `1 xx` + 0x13 with the same repeated line number take 32,001 bytes on disc but 6,400 x 8 = 51,200 bytes in the banks (48 KB = 49,152). The format allows repeated numbers and TextEd keeps duplicates of the first line. With distinct line numbers the plan's bound (about 1.1 KB overhead) holds. Such a file stops with the normal out-of-memory message and keeps the lines read so far. — src/bdos/texted.b:280-307, docs/specs/memory/design-decisions.md:2142-2144
