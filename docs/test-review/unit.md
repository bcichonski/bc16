# Review: unit suites (T15)

Suites: `src/bc64/tests`, `src/bc/tests`, `src/bc81asmc/tests`, `src/tests` (non-e2e), `scripts/tests`.
Categories and decisions: see [README.md](README.md).

## Every unit module passes alone

`python3 run_tests.py --group unit --jobs 1 --timings FILE` runs each unit module in its own process from its suite
directory. Result on the working tree before the fix (load average 3.2 / 6.9 / 5.0 at start): 142 modules, exactly one
failed alone, `bc81asmc_isa_tests`. After the fix all modules pass alone (the same run, repeated at the end of T15).

| Module / test | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/bc81asmc/tests/bc81asmc_isa_tests.py` (module) | `flaky` | `rewrite` | `ModuleNotFoundError: bc818x_isa` alone; it relied on an earlier module putting `src/` on `sys.path`. The module now appends `src/` itself (same pattern as `bc81asmc_bcos_asserts_tests.py`); the tests are unchanged. |

## Slowest unit modules (before: `--jobs 1`, wall seconds, load at start in `timings-before.md`)

These are [historical timings](README.md#reading-the-historical-timings). All seven were reviewed. No change: none has a shared setup that can be cached without changing what a test runs, and
the issue forbids losing a rule. Wall times in the pre-run (load 3 to 12): `bc_string_join_tests` 45.5 s,
`test_bc8186_build` 37.3 s, `bc_cpu8186_tests` 27.7 s, `test_library_needs` 19.2 s, `bc81asmc_obj_tests` 18.8 s,
`test_code_size` 18.1 s, `test_bcos_rom` 12.4 s (unchanged, so before = after).

| Module | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/bc/tests/bc_string_join_tests.py :: StringJoinTests` | `repeated-setup` | `defer (cost is the CLI under test)` | One `bc.py` subprocess per case and mode (`flat`, `--obj`, `--ir`, `--tok`) is the pinned behaviour (#260: all four modes agree); an in-process path would stop testing the CLI flags. A cached compile per `(source, flags)` saves little because the joined and single sources differ in every case. |
| experiment A build (retired in #301) | `repeated-setup` | `defer (build is the test)` | Each test builds a distinct bc8186 target; the build is the thing checked. |
| experiment A compiler (replaced by `src/bc/tests/bc_target8186_tests.py` in #301) | `keep (contract)` | `keep` | Opcode/ISA behaviour tables; contract, not tautology. |
| `src/tests/test_library_needs.py` | `repeated-setup` | `defer (needs a shared-closure rewrite)` | Each lib is compiled per check; caching per module needs a design of its own, not shared setup only. |
| `src/bc81asmc/tests/bc81asmc_obj_tests.py` | `keep (BOF format)` | `keep` | The BOF object format is a contract (G-table); slow cases assemble real programs. |
| `scripts/tests/test_code_size.py` | `keep` | `keep` | Runs the real tool on fixtures; the tool is the subject. |
| `src/tests/test_bcos_rom.py` | `keep` | `keep` | Assembles the real ROM once per check; the ROM is the subject. |

## #205 hand-list notes

| Module | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/tests/test_library_needs.py` (`BDOS_LIBS`, `BCC64_LIBS`) | `trivial` (list) | `defer (hand list is the subject)` | The lists name the libraries whose `.global`/needs the test must see; deriving them by glob would also pick helper and non-library files, so the test would assert less on the real libraries. Needs a manifest-driven rewrite. |
| `src/tests/test_bdos_corpus_textlines.py` (`PROGRAMS`, `LIBRARIES`) | `trivial` (list) | `defer (hand list is the subject)` | Same: a glob also matches files the check does not apply to (headers, `.h`-only, test programs). |
| `src/tests/test_disc_manifest_sources.py` (`MANIFESTS`) | `duplicate` (partial) | `defer (needs the staged-source rule)` | `bcc.bddmanifest` and `work.bddmanifest` list built outputs (`BLINK`, `BCC`, `.O`), which `STAGED` does not model; adding them needs a rule per output kind. |
| `src/tests/test_bdos_modules.py` (`MODULES`) | `trivial` (list) | `defer (hand list is the subject)` | `MODULES` maps each module to the functions it must define; the mapping is the checked contract. |

## Trivial / tautological tests

None found that compare a value with its own definition and that no contract names: the constant tables checked
(`bc818x_isa`, opcode and system-call tables, BOF format) are contracts (`keep (contract)`). No test deleted, merged or
rewritten apart from the import fix above.
