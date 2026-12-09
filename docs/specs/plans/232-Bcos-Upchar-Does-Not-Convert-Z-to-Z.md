# bcOS `upchar` Does Not Convert `z` to `Z` — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It does not contain implementation code. The implementation agent
> discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `upchar` (bcOS metacall `0x11`, `src/bc81asmc/bcOS/bcos.basm`) checks the upper bound with `sub 0x7a`
    followed by "skip when no borrow". For `a` = `0x7a` (`z`) the subtraction gives 0 with no borrow, so `z` is returned
    unchanged while `a`–`y` convert. Since #54 (E13) `C` is the borrow flag; the bound must be `0x7b` so that only bytes
    above `z` are skipped. Every upper-casing in the system goes through this one routine: the bdos shell (`upstring` on
    the command line and file names), `ls`/`cat`/`rm`/`cp`/`cha`/`format`, `bdostls`, TextEd's command letter, the B
    library `upchar`/`upstring` (`strings.b` → `stringsa.basm` `F_upchar` → runtime `upchar` → metacall `0x11`), and the
    monitor's own `os_parse` and `parsehex4`. So `divz` typed at the shell looks up `DIVz.PRG` and fails with
    `error: E0 file not found` although `ls` shows `DIVZ.PRG`.
*   **Goal**: `upchar` maps exactly `a`–`z` to `A`–`Z` and leaves every other byte (`0x00`–`0x60`, `0x7b`–`0xff`)
    unchanged, with its register contract kept (`a` = result, `ci` = the old `a`). A program whose name has `Z` starts when
    typed in lower case.
*   **In scope**: the bound in `upchar`; its header comment and the `docs/04-bcos.md` table row; a ROM-level unit test that
    runs the real routine assembled from `bcos.basm`; one e2e regression test (shell starts a `Z` program typed in lower case,
    and a utility opens a `Z` file name typed in lower case).
*   **Out of scope**: the runtime wrapper `upchar` in `src/bc/runtime.basm` and `F_upchar` in `src/bdos/stringsa.basm`
    (they only forward to metacall `0x11`, no bound of their own — verified); renaming the `DIVZ`/`MODZ`-avoiding names in
    the #136 test (`test_e2e_div_zero.py` uses `QDIV`/`QMOD`; existing test, left as it is); repairing files that an old ROM
    may have created with a lower-case `z` in the name (see D-3).

### 1.1 Technical Summary

*   **Touched components**: bcOS ROM source `src/bc81asmc/bcOS/bcos.basm`; `docs/04-bcos.md`; new tests in
    `src/bc81asmc/tests/` (unit, assembler suite) and `src/tests/` (e2e, area `bdos`).
*   **New patterns / abstractions**: none. The unit test reuses the pattern of `src/bc/tests/bc_compare_helpers_flags_tests.py`
    (assemble `bcos.basm` from source with the real assembler, load it into the emulator's memory, run a routine on the CPU).
*   **Infrastructure changes**: none. The ROM is a build output (G12, #92): "rebuilt" means `./buildos` produces the new
    `bcos_v1_2_0.b81`; nothing binary is committed.
*   **End-state observable behaviour**: at the bdos prompt `helloz` starts `HELLOZ.PRG`; `cat fizz.txt` prints `FIZZ.TXT`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| bcOS ROM (`bcos.basm`) | repo owner (bcichonski) |

```mermaid
flowchart LR
  shell[bdos shell / utilities / B programs] -->|upstring / upchar| rt[runtime upchar / F_upchar]
  rt -->|metacall 0x11| rom[bcOS upchar]
  mon[bcOS os_parse / parsehex4] -->|cal :upchar| rom
```

```mermaid
sequenceDiagram
  participant U as user
  participant S as bdos shell
  participant R as bcOS upchar
  participant D as bdio (catalog)
  U->>S: helloz
  S->>R: each byte of the command line
  R-->>S: HELLOZ
  S->>D: find HELLOZ.PRG
  D-->>S: found, load and run
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcos.basm`, routine `upchar` (`#11`) | the off-by-one bound | Change (immediate `0x7a` → `0x7b`; header comment states the exact range) |
| `docs/04-bcos.md`, metacall table row `11` | describes `upchar` as "`a` → upper-case `a`" | Change: state `a`–`z` → `A`–`Z`, others unchanged, `ci` = old `a` |
| `src/bc/tests/bc_compare_helpers_flags_tests.py` | precedent: assemble `bcos.basm`, run a routine on `bc8183_cpu` | Reference |
| `src/bc81asmc/tests/` (`*_tests.py`, e.g. `bc81asmc_bcos_asserts_tests.py`) | home of the new ROM-level unit test (bcOS lives under `bc81asmc/`) | New test module |
| `src/tests/test_e2e_search_path.py`, `src/tests/e2e_harness.py` (`run_session`, `disc_put`, `read_file`) | e2e precedents for shell sessions and putting a file on a temp disc copy | Reference |
| `src/tests/e2e_areas.py` | every e2e module must be registered with an area | Change (register the new module, area `bdos`; not in `HAPPY`) |
| `src/bc/runtime.basm` `upchar`, `src/bdos/stringsa.basm` `F_upchar` | forwarders to metacall `0x11` | Reference only |

### 2.4 Key Algorithms & Behaviour

*   `upchar` contract after the fix: input byte `a`. If `0x61 <= a <= 0x7a`, result `a - 0x20`; otherwise result `a`.
    `ci` holds the original `a` on return. The two borrow tests stay unsigned (`C` = borrow, E13): "skip if `a - 0x7b` does
    not borrow" (i.e. `a >= 0x7b`), then "skip if `a - 0x61` borrows" (i.e. `a < 0x61`). Instruction count and sizes are
    unchanged (only an immediate changes), so no address in bcOS moves and no `.assert` in `bcos.basm` is affected.
*   Callers: `parsehex4_af` upper-cases before checking `< 'G'`; `z` becoming `Z` (`0x5a`) is still rejected as non-hex.
    `os_parse` compares the first letter with monitor command letters; there is no `Z` command, so `z` stays "unknown".
    TextEd has no `Z` command. Nothing in the system relied on `z` staying lower case (grep of `bdos/*.b`, `bcos.basm`,
    the e2e goldens in `src/bc64/testdata/`: no mixed-case `z` names).
*   E2E fail-first rule: the e2e test must fail on the old ROM. So the `Z` file must be put on the temp disc **from the host**
    with an all-upper-case name (`disc_put`), not created from the shell (`cp hellowrd.prg helloz.prg` would itself create
    `HELLOz.PRG` on the old ROM and then be found, masking the bug).

---

## 3. Key Decisions & Assumptions

*   **D-1 (unit test location and form)**: the boundary test runs the **real** `upchar` assembled from `bcos.basm` on the
    emulator CPU, in a new module in `src/bc81asmc/tests/` (the assembler suite, which owns `bcOS/`), following the
    assemble-and-run pattern of `bc_compare_helpers_flags_tests.py`. It checks all 256 input bytes against the rule in §2.4
    (`a` and `ci`), and names the AC boundaries `` ` `` (`0x60`), `a`, `z`, `{` (`0x7b`), `0x7f`, `0x80`, `0xff` in explicit
    assertions so a failure message points at the boundary. Rationale: AC-2 asks for an emulator/ROM-level test, and the
    unit group needs no build (G12).
*   **D-2 (e2e test)**: one new module `src/tests/test_e2e_upchar_z.py` (area `bdos`, not `HAPPY`: it is a bug regression,
    not a main flow). One session on a temp copy of `os.bdd` with host-placed `HELLOZ.PRG` (a copy of the built
    `HELLOWRD.PRG` bytes) and `FIZZ.TXT` (short text): type `helloz` (expects `Hello world!`) and `cat fizz.txt` (expects the
    text, no `error:`). Kept to one boot (tens of seconds at most, owner preference for light e2e).
*   **D-3 (old lower-case names)**: no migration. A file that an old ROM created from the shell with a lower-case `z` in its
    name (e.g. `HELLOz.PRG`) can no longer be addressed by typing it; `ls` still shows it. Such names only come from the
    bug itself; discs are rebuilt from manifests with upper-case names.
*   **D-4 (docs/decisions)**: `docs/04-bcos.md` row `11` and the `upchar` header comment in `bcos.basm` state the exact
    range and the `ci` output. No new design decision: the fix restores the documented intent under E13.
*   **D-5 (size log)**: size log skipped: estimated code-length change ≤ 2 % (estimate: 0 bytes — one immediate operand).
*   **Assumption A-1**: "keeps its register contract" means `a` = result and `ci` = old `a` (as the header comment says);
    flags after return are not part of the contract (no caller reads them — `parsehex4_af` and `os_parse` set flags again
    before testing). Low stakes; no Open Question.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| upper bound immediate | `0x7b` | first byte above `z` | `bcos.basm` `upchar` |
| e2e program name | `HELLOZ.PRG` (copy of `HELLOWRD.PRG`), typed `helloz` | `Z` last, so the old bug gives `E0 file not found` | new e2e module |
| e2e file name | `FIZZ.TXT`, typed `cat fizz.txt` | two `z`s through a utility's `upstring` | new e2e module |
| e2e area / tier | `bdos`, not `HAPPY` | regression, not main flow | `e2e_areas.py` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Fix the `upchar` bound, docs, ROM-level boundary test | — | `Low` |
| `T2` | E2E: lower-case `z` program and file names reach `Z` files | `T1` | `Medium` |

### T1 — Fix the `upchar` bound, docs, ROM-level boundary test

*   **Goal**: bcOS `upchar` converts `a`–`z` (including `z`) and nothing else; documented exactly; proven by a unit test
    that runs the real routine.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm` (`upchar`, CRLF file, lines ≤ 80 chars); `docs/04-bcos.md` (metacall table
    row `11`); `src/bc/tests/bc_compare_helpers_flags_tests.py` (assemble-and-run pattern); new module in
    `src/bc81asmc/tests/` named `*_tests.py`.
*   **Definition of Done**: the bound is `0x7b`; the header comment and the docs row state `a`–`z` → `A`–`Z`, every other
    byte unchanged, `ci` = old `a`; the new unit test passes and fails when the bound is temporarily put back to `0x7a`
    (prove by editing the file, not by git commands); `cd src/bc81asmc && python3 -m unittest discover -s tests -t . -p
    "*_tests.py"` and `python3 run_tests.py --group unit < /dev/null` are green; `src/tests/test_source_line_rules.py`
    still passes.
*   **Tests expected**: unit (assembler suite): all 256 inputs against the rule; explicit boundary assertions for `0x60`,
    `0x61`, `0x7a`, `0x7b`, `0x7f`, `0x80`, `0xff`; `ci` equals the input in every case. Tests stay silent (G11).
*   **Tests to modify**: None.

### T2 — E2E: lower-case `z` program and file names reach `Z` files

*   **Goal**: a booted system shows the fix: typing `helloz` runs `HELLOZ.PRG`, `cat fizz.txt` prints `FIZZ.TXT`.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py` (`run_session`, `disc_put`, `OS_DISK`, `ATTR_*`); `src/tests/test_e2e_search_path.py`
    (session helper style); `src/tests/e2e_areas.py` (register the module, area `bdos`); `src/bdos/cat.b`, `src/bdos/bdos.b`
    (the `upstring` callers); README "Testing".
*   **Definition of Done**: new module `src/tests/test_e2e_upchar_z.py` per D-2, registered in `e2e_areas.py` (area
    `bdos`, not `HAPPY`); the files are placed from the host on a temp copy of the built `os.bdd` (never via shell `cp`);
    the test passes on the fixed ROM and fails on the old one (prove by temporarily reverting the bound in
    `bcos.basm`, rebuilding with `cd src && ./buildos`, running the test, restoring the fix and rebuilding — file edits, no
    git commands); `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` are green; one session, tens of
    seconds at most.
*   **Tests expected**: e2e (bdos area): shell program lookup with `z` typed lower case; a utility (`cat`) opening a file
    name with `z` typed lower case; no `error:` in the output. Tests stay silent (G11).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors (the ROM is rebuilt from the
    fixed source; `bcos.basm`'s `.assert`s still hold).
*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — green.
*   **E2E (dev loop)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` — green.
*   **Full suite (finalize only)**: `python3 run_tests.py < /dev/null` — green.
*   **Observable behaviour**: headless session on a copy of `os.bdd` with `HELLOZ.PRG` added: `helloz` prints
    `Hello world!`.
*   **Git hygiene**: `git status` shows only sources/tests/docs/plan files; no build output tracked.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is low-stakes and does not affect correctness of the AC |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 needs T1's ROM to pass |
| Required infra reflected | N/A | no toggles, no infra |

**Self-review note**: the fix is a single immediate; the risk is in the tests. The e2e must place the `Z` files from the
host, or the old bug would create a matching lower-case name and the test would pass on the broken ROM. The unit test
must run the routine as assembled from source (not a Python re-implementation of the rule). `bcos.basm` is CRLF and its
lines are capped at 80 characters.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
