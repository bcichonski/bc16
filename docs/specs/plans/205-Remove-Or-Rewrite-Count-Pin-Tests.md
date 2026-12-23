# Tests: remove or rewrite tests that pin counts or exact lists of growing sets Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: Some tests pin *how many* things exist, or the *exact list* of them, instead of the rule those
    things follow. They break each time a module, header, routine or catalog entry is legitimately added. Under
    `/grind` every existing test is protected (test-guard), so each such break costs a spec amendment and a rework
    loop (#105 A1/A3, #123/#124 collisions on `len(ALL_FUNCTIONS) == 37`).
*   **Goal**: Review every suite (`src/tests`, `src/*/tests`, `scripts/tests`) for count and exact-inventory pins.
    For each one, decide **delete** (another test already covers the rule), **rewrite** (test the rule: membership,
    consistency with a manifest, glob or source table, "every X has Y") or **keep** (the exact value is a real
    contract, with a one-line code comment saying why). After the change, adding an e2e module (also a slow one), a
    bcc64 tool header or a library routine breaks no existing test.
*   **In scope**: #205 only: count pins and exact-inventory pins of growing sets, and the comments on kept exact
    values. The owner folded #205 into #319 on 2026-12-23. #319's AC allows #205 to be closed before #319.
*   **Out of scope (→ #319)**: the rest of #319 Part A (duplicate setup, flaky tests, wrong areas, timings) and all of
    Part B (one test run per story). The coverage gaps found during the review (§2.5, "Out of scope → #319") go to
    #319 as notes and get no task here. No production code, no docs page and no `CLAUDE.md` changes.

### 1.1 Technical Summary

*   **Touched projects**: test modules only: `src/tests/` (unit and e2e), `src/bc/tests/`, `src/bc64/tests/`,
    `src/bc81asmc/tests/`, and one module under `scripts/tests/` (`test_code_size.py`).
*   **New patterns / abstractions**: none. Rewritten tests check rules (lower bounds, set consistency with the
    source table or the module's own `.global` lines, non-vacuity) and never a new count.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: in a scratch copy of the tree, a dummy e2e module (registered in
    `MODULE_AREA` and `SLOW`), a dummy bcc64 header with its `.b`, and a dummy routine in a bdos and a bcc64
    `*a.basm` module break none of the affected unit modules (§5, AC 2 probe). The PR body holds the review table
    of §2.5 (AC 1).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 test suites (`src/tests`, `src/*/tests`, `scripts/tests`) | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    subgraph unit["unit group (run_tests.py --group unit)"]
        BM[test_bdos_modules] -->|reads| BDOSA["src/bdos/*a.basm"]
        CM[test_bcc64_modules] -->|reads| BCCA["src/bcc64/*a.basm"]
        CH[test_bcc64_headers] -->|globs| BCCH["src/bcc64/*.h, *.b"]
        TA[test_areas] -->|imports| AREAS["src/tests/e2e_areas.py (MODULE_AREA, HAPPY, SLOW)"]
        IR[bc_ir_ops_tests] -->|reads| BCIR["src/bc/bc_ir.py BINARY_OPERATORS"]
        ISA[test_bc818x_isa, test_cpu_isa, ...] -->|reads| ISAPY["src/bc818x_isa.py"]
    end
    subgraph e2e["e2e group (build first)"]
        BD[test_e2e_bcc_disc] -->|check_disc_structure| MAN["src/*.bddmanifest -> built *.bdd"]
        UD[test_e2e_utils_disc] -->|check_disc_structure| MAN
        ED[test_e2e_disc] -->|test_os_bdd_matches_manifest| MAN
    end
```

#### Flow diagram

```mermaid
flowchart TD
    A[Flagged test] --> B{Does another test already check the rule?}
    B -- yes --> D[delete]
    B -- no --> C{Is the exact value a real contract?<br/>frozen format, frozen bc8183 ISA table,<br/>owner-fixed disc layout, disc geometry}
    C -- yes --> K[keep + one-line comment why]
    C -- no --> R[rewrite as the rule:<br/>membership / consistency / every X has Y]
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/tests/test_bdos_modules.py` | Static and tool checks of the bdos library modules `src/bdos/*a.basm`. Hand table `MODULES`, a count test (`len(ALL_FUNCTIONS) == 37`) and an object test that wants each object's sections to equal the listed routines exactly. Module docstring states a stale count ("The 31 library routines"). | Change (rewrite) |
| `src/tests/test_bcc64_modules.py` | The same checks for the bcc64 asm modules (`basma`, `basm2a`). Two tests want the exported routines to equal the hand table exactly. | Change (rewrite) |
| `src/tests/test_bcc64_headers.py` | `test_modules_exist` pins the exact list of `src/bcc64/*.h` stems. The include rule is already in `test_each_module_starts_by_including_its_header`. | Change (rewrite) |
| `src/tests/test_areas.py` | `MapTests.test_happy_ids_of_a_module` pins `len(happy_ids("test_e2e_bdos")) == 5` and two real-module examples. `MapTests.test_assembler_has_no_e2e_module` pins an empty area. The `len(SLOW) == 8` pin is already gone (now `SlowTests.test_every_slow_entry_is_a_mapped_module_listed_once`). | Change (rewrite two tests) |
| `src/bc/tests/bc_ir_ops_tests.py` | `TemplateTests.test_binary_operator_templates` checks its own expected table with `len(expected) == 17`. The source of truth is `bc_ir.BINARY_OPERATORS`. | Change (rewrite the count line) |
| `src/tests/test_bc818x_isa.py`, `src/bc64/tests/test_cpu_isa.py` | Exact counts over the frozen bc8183 ISA: the 16 opcode nibbles, the bc8183 form count of 67 and the family counts, and the hidden short aliases. | Change (comment only) |
| `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` | `NegatedJrxTests` counts its generated case matrix (`4 * 2 * 2 * 2`). | Change (rewrite the count line) |
| `scripts/tests/test_code_size.py`, `scripts/code_size.py` (`discover`) | `RepoCheck.test_repo_discovers_the_known_programs` counts 13 bdos and 5 code programs on the real tree. | Change (rewrite) |
| `src/tests/test_bof.py`, `src/bc81asmc/tests/bc81asmc_obj_tests.py` | The BOF v1 `HELLO.O` is 99 bytes, a frozen format example. | Change (comment only) |
| `src/tests/test_run_tests.py` | `SelectionTests.test_suite_order_and_groups` pins the `run_tests.py` suite list and order (kept). `test_group_filtering` repeats that list. | Change (comment one, rewrite one) |
| `src/tests/test_e2e_bcc_disc.py` | `BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` duplicates `test_bcc_bdd_matches_manifest`. `WorkDiscTests` pins the three system files and 1856 free sectors. | Change (delete one test, comment two, add the catalog-names-unique test, A1) |
| `src/tests/test_e2e_utils_disc.py` | Two exact-catalog tests (utils.bdd, os.bdd). The os.bdd one only duplicates the manifest check. The utils.bdd one also stands for "no system utility on utils.bdd". | Change (delete one test, rewrite one, add the catalog-names-unique tests for utils.bdd and os.bdd, A1) |
| `src/tests/test_e2e_bdos_format_quick.py` | `test_quick_format_keeps_exactly_the_system_entries` pins `BOOT DISC BDOS`. | Change (comment only) |
| `src/tests/test_e2e_disc.py` (`check_disc_structure`, `DiscStructureTests.test_os_bdd_matches_manifest`) | The manifest check that covers most of what the exact-catalog tests checked: same name set as the manifest, entry numbers and start positions of each manifest name equal to the plan, entry numbers non-decreasing and end positions rising, boot file first. It does **not** reject a repeated catalog name (A1, see §2.4). | Reference (unchanged) |
| `src/tests/e2e_areas.py`, `src/bc/bc_ir.py`, `src/bc818x_isa.py`, `src/bdos/*a.basm`, `src/bcc64/*a.basm`, `src/*.bddmanifest` | Sources of truth that the rewritten tests read. | Reference (unchanged) |

### 2.4 Key Algorithms & Behaviour

**What counts as flagged.** The review flagged every test that asserts a count of an inventory, or the exact
list or set of an inventory, that grows with the codebase: e2e modules, area-map entries, happy ids, headers,
library or tool routines, ISA forms, disc catalog entries, suites. The sweep grepped all 276 tracked test files for
`assertEqual(len(`, the reversed `assertEqual(N, len(`, `assertEqual(sorted(`, `assertEqual(set(`, `assertEqual(list(`,
`assertCountEqual`, bare `assert len(`, `assertEqual(sum(`, comparisons of `len()` with literals, literal list/tuple/set equality, and
`listdir`/`glob` equality, plus test names with `exactly`, `count`, `there_are`, `holds_the`. Not flagged: counts of a
test's own output (diagnostics, emitted bytes, lines of one run), sizes of fixture data and temp folders,
uniqueness checks (`len(x) == len(set(x))`), and lower bounds (`assertGreater`), since none of them breaks when the
codebase grows.

**Rewrite rules** (what the rewritten test must check; the agent picks the code):

*   **bdos library modules** (`test_bdos_modules.py`):
    *   No count. The hand table `MODULES` is a **lower bound**: every listed routine is exported by its listed
        module (already `test_each_routine_is_exported_by_exactly_one_module_with_its_own_section`, unchanged), and
        no routine is listed twice (this replaces `test_there_are_30_routines`; uniqueness only).
    *   Object check (`test_every_module_assembles_to_an_object_of_global_f_sections`): each module assembles;
        every listed routine's `F_name` is among the object's sections (subset, not equality); the object's sections
        and globals are the same set (every section is exported, the rule the docstring states). A routine added to a
        module, listed or not, breaks nothing.
    *   The module docstring loses its stale routine count. No other number replaces it.
*   **bcc64 asm modules** (`test_bcc64_modules.py`): the same shape. The listed routines are a subset of the
    module's `.global` names and of its object's sections. Globals and sections are the same set. Each listed
    routine has exactly one `F_name:` label. No `.global` or `.sect` name is declared twice in a module source
    (the old sorted-list equality caught a duplicate declaration, and the assembler merges repeated `.global`s
    silently, so the uniqueness check must stay). The module set stays the hand table (it also names the B source that
    links each module, which a glob cannot give).
*   **bcc64 headers** (`test_bcc64_headers.py::test_modules_exist`): no stem list. The rule: the `src/bcc64/*.h` glob is
    not empty (so the per-header tests are not vacuous), and every header has a `.b` of the same stem beside it. The
    `#include` rule stays in `test_each_module_starts_by_including_its_header`.
*   **Happy ids** (`test_areas.py::test_happy_ids_of_a_module`): no count and no example that pins today's `HAPPY`
    content of a real module (`test_e2e_bdos` → 5, `test_e2e_bdos_args` → none, `test_e2e_rom` → itself all go). The
    rule, over the real map: for every mapped module, each id `happy_ids` returns is in `HAPPY`, belongs to that module
    (the module name itself or the `module.` prefix) and keeps `HAPPY` order; the `tests.` prefix gives the same
    result; and every `HAPPY` id is returned for its own module (completeness, without re-implementing the filter).
    An unmapped module name gives an empty list.
*   **Empty area** (`test_areas.py::test_assembler_has_no_e2e_module`): it pins today's state ("the assembler has no
    e2e module yet"), so the first assembler e2e module breaks it. The rule behind it: `areas_with_modules` leaves
    out an area that has no module in the given list. Shown on a synthetic module list, not on the real tree.
*   **Program discovery** (`scripts/tests/test_code_size.py :: RepoCheck.test_repo_discovers_the_known_programs`):
    no `13` / `5` counts. The rule on the real tree: each prefix (`bdos/`, `code/`) finds at least one program; every
    discovered id maps to an existing `.b` with a `main`; every disc program the manifests link from `src/bdos/`
    (`bdos/<stem>.prg`) is discovered as `bdos/<stem>`; a library is never discovered (the existing `bdos/std`,
    `code/stdio` checks stay).
*   **Group filtering** (`test_run_tests.py :: SelectionTests.test_group_filtering`): no repeated suite list. The
    rule: `filter_suites` for `unit` / `e2e` gives the suites of `build_suites()` whose group is that one, in build
    order, and `all` gives every suite. The suite list and order themselves stay pinned once, in
    `test_suite_order_and_groups` (kept, comment).
*   **Negated `jrx` cases** (`bc81asmc_opcode_agreement_tests.py :: NegatedJrxTests.test_negated_jrx_decodes_with_the_right_length`):
    no `4 * 2 * 2 * 2`. The guard becomes coverage: the selected cases include every combination of a negated
    test (`NEGATED`) × taken / not taken × forward / backward × label / register form. Extra cases do not fail it.
*   **utils.bdd carries no system utility** (`test_e2e_utils_disc.py :: UtilsDiscStructureTests.test_catalog_is_exactly_boot_catalog_system_texted_calc_hellowrd_theodore`):
    the exact list goes, its real rule stays (docs/05-bdos.md: a utils disc booted alone has "none of the system
    utilities"; the session test only tries `ls`). The rule: no `.PRG` with the `S` attribute in `disc.bddmanifest`
    (the system utilities, read from the system manifest, not listed in the test) is in the `utils.bdd` catalog.
    The manifest check covers the rest of the catalog.
*   **Binary operator templates** (`bc_ir_ops_tests.py::test_binary_operator_templates`): the test's expected table
    covers exactly the operators of `bc_ir.BINARY_OPERATORS` (set consistency with the source table), not `17`.

**Keep rule.** A kept exact value gets **one** line of code comment at the assertion. The comment says which
contract the value is: the frozen bc8183 form table (the `.BAI` form ids are its indexes, #119/#300; new forms are
bc8186 forms), the 4-bit opcode nibble space, the frozen BOF v1 `HELLO.O` example, the work disc layout the owner
fixed (#129: system files only), the disc geometry (2048 − 192 allocatable sectors), the three system entries a
quick format keeps, the `run_tests.py` suite contract. A comment is the only change to a
kept test. The assertion stays as it is.

**Delete rule.** A test is deleted only when another test already checks its rule (§2.5 names it), or when the
part no other test checks is added back as a rule (A1).
`check_disc_structure` (used by `test_bcc_bdd_matches_manifest`, `test_utils_bdd_matches_manifest` and
`test_e2e_disc.DiscStructureTests.test_os_bdd_matches_manifest`) asserts that the catalog name **set** equals the
manifest's, that the number and start of each manifest name's entry equal the plan, that entry numbers do not fall and
end positions rise, and that the boot file is first. It looks entries up by name in a map, so repeated names collapse
into one, and it allows equal entry numbers. So a second catalog entry with a manifest name passes it. One example is
a shorter copy with the same number placed just before the real entry: its end still lies between its neighbours'
ends. The exact catalog lists rejected that, because they compared every catalog row. No other test rejects a
repeated catalog name today (grep over all tests; `ftool_mkdisc` rejects a duplicate only in the manifest, not in
the built image). None of the deleted tests is a `HAPPY` id (checked).

**Catalog names unique (A1).** This is the part of the exact-catalog tests that nothing else covers, and it is kept as
a rule. On `bcc.bdd`, `utils.bdd` and `os.bdd`, every catalog entry has a different name, and the catalog names,
each counted as often as it occurs, are exactly the names of the disc's manifest plan. With the set check of
`check_disc_structure` this is the same as "each manifest name is in the catalog exactly once". The test lists no
names and pins no number: both sides come from the catalog and the manifest. `work.bdd` needs nothing new (its kept
exact list already rejects a repeat). `basm.bdd` lost no test in this story. The shared helper `check_disc_structure`
is not changed, because it backs tests outside `Tests to modify`. The rule goes into new tests in the two T2 modules.

### 2.5 Review table (AC 1; the PR body copies it)

`file :: Class.test` — decision — reason. "comment" = keep + one-line contract comment (a `Tests to modify` entry).

**Delete**

| Test | Decision | Reason |
| :--- | :--- | :--- |
| `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` | delete | Hard-codes the `bcc.bdd` catalog. `test_bcc_bdd_matches_manifest` already checks the disc against `bcc.bddmanifest` (names, order, boot first). The one part it misses, a repeated catalog name, becomes a new rule test (A1, §2.4 "Catalog names unique"). |
| `src/tests/test_e2e_utils_disc.py :: UtilsDiscStructureTests.test_os_bdd_catalog_is_exactly_the_system_utilities` | delete | Hard-codes the `os.bdd` catalog. `test_e2e_disc.DiscStructureTests.test_os_bdd_matches_manifest` covers it, except for a repeated catalog name, which becomes a new rule test (A1). |

**Rewrite**

| Test | Decision | Reason |
| :--- | :--- | :--- |
| `src/tests/test_bdos_modules.py :: BdosModulesTests.test_there_are_30_routines` | rewrite | `len(ALL_FUNCTIONS) == 37` breaks on every new routine (#123/#124). Becomes "no routine is listed twice". The export rule is already in the next test. |
| `src/tests/test_bdos_modules.py :: BdosModulesTests.test_every_module_assembles_to_an_object_of_global_f_sections` | rewrite | Object sections must equal the listed routines exactly. Becomes "listed ⊆ sections, sections = globals". |
| `src/tests/test_bcc64_modules.py :: Bcc64ModulesTests.test_each_module_exports_exactly_its_routines_each_in_its_own_section` | rewrite | Globals and sections must equal the hand table exactly. Becomes "listed ⊆ globals, globals = sections, one label per listed routine". |
| `src/tests/test_bcc64_modules.py :: Bcc64ModulesTests.test_every_module_assembles_to_an_object_of_global_f_sections` | rewrite | Same exact-inventory pin on the object. Becomes "listed ⊆ sections, sections = globals". |
| `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` | rewrite | Exact list of `src/bcc64/*.h` stems breaks on a new tool header (#105 A1). Becomes "the glob is not empty and every header has its `.b`". |
| `src/tests/test_areas.py :: MapTests.test_happy_ids_of_a_module` | rewrite | `len(happy_ids("test_e2e_bdos")) == 5` breaks when a bdos main flow joins `HAPPY`. Becomes "not empty, all of the module's own ids, in `HAPPY` order". |
| `src/tests/test_e2e_utils_disc.py :: UtilsDiscStructureTests.test_catalog_is_exactly_boot_catalog_system_texted_calc_hellowrd_theodore` | rewrite | Hard-codes the `utils.bdd` catalog (`test_utils_bdd_matches_manifest` covers names and order). Its real rule, "no system utility on utils.bdd", is not covered elsewhere (the session test tries only `ls`), so it becomes "no `S`-attribute `.PRG` of `disc.bddmanifest` is on utils.bdd". |
| `src/tests/test_areas.py :: MapTests.test_assembler_has_no_e2e_module` | rewrite | Pins today's empty assembler area, so the first assembler e2e module breaks it. Becomes "`areas_with_modules` leaves out an area with no module" on a synthetic module list. |
| `src/tests/test_run_tests.py :: SelectionTests.test_group_filtering` | rewrite | Repeats the live suite inventory three times. Becomes "a group filter gives the suites of that group in build order; `all` gives every suite". The list stays pinned once in `test_suite_order_and_groups`. |
| `scripts/tests/test_code_size.py :: RepoCheck.test_repo_discovers_the_known_programs` | rewrite | `13` bdos and `5` code programs break on every new program. Becomes "each prefix finds programs, every id is a `.b` with `main`, every bdos disc program of the manifests is found, no library is found". |
| `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py :: NegatedJrxTests.test_negated_jrx_decodes_with_the_right_length` | rewrite (the count line only) | `4 * 2 * 2 * 2` counts a generated test matrix (negated test × taken/not taken × direction × label/register), not an encoding space. Becomes "every combination is present"; extra cases do not fail it. |
| `src/bc/tests/bc_ir_ops_tests.py :: TemplateTests.test_binary_operator_templates` | rewrite (the count line only) | `len(expected) == 17` pins the test's own table. Becomes "the expected table covers exactly `bc_ir.BINARY_OPERATORS`". The per-operator template checks stay. |

**Keep (comment)**

| Test | Decision | Reason |
| :--- | :--- | :--- |
| `src/tests/test_bc818x_isa.py :: FormTableTests.test_form_count_per_family` | keep, comment | The bc8183 form table is frozen: 67 forms, and the `.BAI` form ids are their indexes (#119, #300). New forms are bc8186 forms with their own `E3`–`E6` encodings. |
| `src/tests/test_bc818x_isa.py :: OpcodeTests.test_each_nibble_has_exactly_one_group_name` | keep, comment | 16 = the 4-bit opcode nibble space; it cannot grow. |
| `src/tests/test_bc818x_isa.py :: FormTableTests.test_only_the_short_alias_is_not_emitted` | keep, comment | The four `*.reg_short` aliases are the only non-emitted forms of the frozen ISA form table. A new hidden form is a deliberate ISA change. |
| `src/bc64/tests/test_cpu_isa.py :: CpuIsaTests.test_decode_table_is_the_isa_opcode_table` | keep, comment | `len(instructions) == 16`: the decode table covers the 4-bit opcode nibble space. |
| `src/tests/test_bof.py :: HelloTests.test_hello_exact_bytes` | keep, comment | BOF v1 `HELLO.O` = 99 bytes, the frozen format example (G15). |
| `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestHello.test_doc07_hello_o_byte_exact` | keep, comment | The same frozen 99-byte BOF v1 example, from the assembler side. |
| `src/tests/test_run_tests.py :: SelectionTests.test_suite_order_and_groups` | keep, comment | The suite list and order are `run_tests.py`'s contract (groups, summary order, CI). A new suite is a deliberate change of that contract. |
| `src/tests/test_e2e_bcc_disc.py :: WorkDiscTests.test_catalog_is_exactly_the_three_system_files` | keep, comment | The owner fixed `work.bdd` as the system files only (#129). The manifest check alone would accept a program added to `work.bddmanifest`. |
| `src/tests/test_e2e_bcc_disc.py :: WorkDiscTests.test_work_bdd_has_all_data_sectors_free` | keep, comment | 1856 = disc geometry: 2048 sectors minus the 192 reserved (boot, catalog, BDOS range up to 12/0). |
| `src/tests/test_e2e_bdos_format_quick.py :: BdosFormatQuickSystemDiscTests.test_quick_format_keeps_exactly_the_system_entries` | keep, comment | A quick format keeps exactly the three fixed system entries (boot, catalog, BDOS.SYS). That is the behaviour under test. |

**Keep (no edit: rule, consistency or frozen table, no growing-set pin)**

| Test | Decision | Reason |
| :--- | :--- | :--- |
| `src/tests/test_areas.py :: SlowTests.test_slow_holds_the_eight_retimed_modules` | already done | Gone on master. Replaced by `SlowTests.test_every_slow_entry_is_a_mapped_module_listed_once` (unique, ⊆ `MODULE_AREA`). The issue's suggested extra rule "every SLOW module has a pin or a happy id" does not hold on master (24 of 31 SLOW modules have neither), so it is not added. |
| `src/tests/test_areas.py :: MapTests.test_map_names_no_missing_module` | keep | `MODULE_AREA` = discovered e2e modules. Consistency with the glob. Registering a new module is the documented rule (README "Testing"). |
| `src/tests/test_areas.py :: TriggerTests.test_object_build_tooling_triggers_everything_by_an_explicit_rule` | keep | Set equality with `AREAS` (a rule: tooling triggers every area), no literal count. |
| `src/tests/test_bdos_modules.py :: BdosModulesTests.test_each_routine_is_exported_by_exactly_one_module_with_its_own_section` | keep | `holders == [stem]` is uniqueness of the exporter, not an inventory. A new routine breaks nothing. |
| `src/tests/test_bcc64_modules.py :: Bcc64ModulesTests.test_b_sources_link_their_module_and_have_no_asm` | keep | Exactly one `#link` line per B source is a rule, not a growing set. |
| `src/tests/test_bc818x_isa.py :: RegisterTests.*, OpcodeTests.test_opcode_nibbles, OpcodeTests.test_group_names_are_the_cpu_handler_suffixes, FormTableTests.test_pinned_layouts, FormTableTests.test_fixed_nibbles_and_bits` (exact bc8183 value tables) | keep | Frozen bc8183 ISA tables (bc8186 additions live in separate tables). The module docstring already states that the numbers are written out on purpose. |
| `src/tests/test_bc818x_isa.py :: FormTableTests.test_keys_are_unique` | keep | Uniqueness plus consistency with `FORMS_BY_KEY`. |
| `src/tests/test_isa_bc8186.py :: …test_bc8183_has_exactly_its_own_registers_and_pairs` | keep | Consistency (`registers_of(bc8183) == REGISTERS`), no literal. |
| `src/tests/test_basmi_forms.py :: BasmiFormsTests.test_no_other_form_defines_and_the_count` | keep | Consistency of `basmi.h`'s `BAI_F_*` and `BAI_FORMS` with the bc8183 forms, no literal. |
| `src/tests/test_basm2_forms.py :: Basm2FormsTests.test_mv_follows_the_forms_and_every_entry_fits` | keep | Table length is derived from the bc8183 forms, no literal. |
| `src/tests/test_basmtab.py` (form/table checks) | keep | Consistency with `bc818x_isa` (keys, order of `PROMOTED_FORM_KEYS`), no literal count. |
| `src/bc81asmc/tests/bc81asmc_isa_forms_tests.py`, `bc81asmc_opcode_agreement_tests.py` (grammar ↔ ISA set differences `== []`, `assertGreater(len(...), 50)`) | keep | Two-way consistency between the grammar and the ISA. Lower bounds only guard against an empty scan. |
| `src/bc64/tests/test_cpu_isa.py :: CpuIsaTests.test_alu8_dispatch_keys_are_the_isa_ops`, `test_alu16_dispatch_keys_are_the_isa_codes` | keep | Set consistency of the CPU and the ISA. |
| `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_library_objects_and_headers_are_read_only`, `test_every_header_on_bcc_and_basm_is_texted_equal_to_its_source` (tuples `HEADERS`, `OBJECTS`) | keep | Iteration lists, not pins. Adding a library file to the disc breaks nothing. See the #319 note below. |
| `src/tests/test_e2e_bdos.py :: BdosShellTests.test_ls_lists_catalog` (marker `ED catalog entries free`), `src/tests/test_e2e_disc.py :: DiscSessionTests.test_ls_all_lists_every_file` and the `ls` goldens (e.g. `src/bc64/testdata/e2e/disc_ls_all.golden.txt`) | keep | Golden snapshots of an `os.bdd` session. `DISC_MASKS` hides positions but on purpose keeps names, order and presence of a line. A change of the system disc goes through the documented `--update-golden` step. No AC 2 addition (e2e module, bcc64 header, library routine) changes `os.bdd`. The `ED` marker repeats what the golden pins. See the #319 note. |
| `src/tests/test_e2e_disc.py :: DiscStructureTests.test_manifest_has_system_file_of_160_sectors` | keep | Not a growing set. 160 is the boot loader range, a disc contract stated in `disc.bddmanifest`. |
| `src/tests/test_e2e_harness.py :: ManifestHelperTests.test_ls_line_of_every_planned_entry_is_in_a_real_ls_session` | keep | `len(planned) == len(listed)` is consistency with the manifest. |
| `src/tests/test_e2e_shared_modules.py :: SharedModulesTests.test_bofw_records_flush_rules_and_disc_full` | keep | `set(bof.RECORD_NAMES) == tags`: every record kind of the frozen BOF v1 is exercised (consistency). |
| `src/tests/test_e2e_basm*_errors.py`, `test_e2e_bcc64_*_errors.py`, `test_e2e_bcc64_bcc_join.py`, `test_e2e_basm_assert.py`, `test_e2e_basm_af_pairs.py`, `test_e2e_basm2_forms_generated.py` (`len(CASES) == out.count(error)`) | keep | Consistency between the test's own case table and the output. |
| `src/tests/test_bcos_rom_cpu.py :: RomCpuTests.test_every_obj_command_carries_cpu_bc8183`, `src/tests/test_bcos_rom.py :: …test_main_first_then_modules_in_link_order` | keep | Consistency with `bcos_rom.source_paths` and uniqueness. |
| `src/tests/test_bdioh_codes.py :: BdiohCodesTests.test_error_codes_found` | keep | `>= 19` is a lower bound (non-vacuity). Growth never breaks it. |
| `src/tests/test_bc8186_build.py :: ExperimentPathsTests.test_experiment_returns_the_program_object_and_text_paths`, `DiscStagingTests.test_only_the_swapped_files_come_from_the_experiment` | keep | Consistency with the helper's own `BCC_TOOLS` / `SWAP_*` tables. |
| `src/tests/test_run_tests.py :: SelectionTests.test_real_tree_partition_has_no_overlap_and_no_gap` | keep | Consistency with `os.listdir` (rule: every test module is in exactly one suite). |
| `src/tests/test_run_tests_e2e_options.py` (counts against its fake `MODULES` list) | keep | Fixture-based, not the real tree. The real-map test is subset consistency. |
| `scripts/tests/test_make_release.py :: …test_exactly_snapshot_plus_rom_and_notes` | keep | Consistency with the frozen legacy snapshot commit. |
| `scripts/tests/test_make_web.py`, `test_code_size.py`, `test_pages_workflow.py`, `test_web_site.py`, `test_experiment_a.py` | keep | Temp-tree fixtures or consistency with `os.listdir`/manifests, no pin of the real tree. |

**Out of scope → #319** (coverage gaps, not count pins; adding an item breaks nothing, it is just not covered):

*   `src/tests/test_library_needs.py` (`BDOS_LIBS`, `BCC64_LIBS`), `src/tests/test_bdos_corpus_textlines.py`
    (`PROGRAMS`, `LIBRARIES`) and `src/tests/test_disc_manifest_sources.py` (`MANIFESTS` leaves out `bcc.bddmanifest`
    and `work.bddmanifest`) iterate hand lists, so a new library, program or manifest is not checked.
*   `src/tests/test_e2e_bcc_disc.py`'s read-only and TextEd checks iterate `HEADERS` / `OBJECTS`. They could take the
    `.O` / `.H` set from the catalog instead.
*   `src/tests/test_bdos_modules.py`'s link test and B-body test cover only the routines listed in `MODULES`, not
    every routine a module exports.
*   The free-catalog-entry figure of `os.bdd` (`ED` = 248 − 11 entries) is pinned in the `test_e2e_bdos` marker
    and in the `ls` goldens, because `DISC_MASKS` masks only the free-sector figure. Masking or deriving it would
    change the harness and every golden. That is a golden-policy choice for #319, not a count-pin rewrite.

---

## 3. Key Decisions & Assumptions

*   **Decision D1 (scope)**: #205 only (count and exact-inventory pins of growing sets, plus contract comments). Other
    findings become "Out of scope → #319" notes (§2.5), not tasks. Why: the owner folded #205 into #319, and #319's AC
    allows #205 to close first. Memory rule: a scope cut goes to an existing issue.
*   **Decision D2 (hand tables become lower bounds)**: the `MODULES` tables of `test_bdos_modules.py` and
    `test_bcc64_modules.py` stay, as the routines that *must* be exported. Exported ⊇ listed. Sections = globals is
    the per-module rule. Why: this matches the issue's "every routine listed is exported". The table keeps catching
    a lost routine, and a new routine breaks nothing. The module set is not switched to a glob discovery in this
    story (the bcc64 table also names the linking B source; the #319 note records the remaining gap).
*   **Decision D3 (delete only with a named covering test)**: each deletion names the test that already checks the
    rule (§2.5). Two exact-catalog e2e tests go (the third, utils.bdd, is rewritten: its "no system utility" rule is
    covered nowhere else) because `check_disc_structure` checks names, order and boot
    position against the manifest. `check_disc_structure` does not reject a repeated catalog name, so (A1) that rule
    is added back as new tests ("catalog names unique, compared with the manifest", §2.4) on `bcc.bdd`, `utils.bdd`
    and `os.bdd`. These tests pin no count and no list. The shared helper stays unchanged.
*   **Decision D4 (keep = unchanged assertion + one-line comment)**: a kept test changes only by one comment line at
    the pinned value, which names the contract. The `test_bc818x_isa.py` exact-table tests that are not count pins
    get no comment: their module docstring already says the numbers are written out on purpose.
*   **Decision D5 (AC 2 proof is a probe, not a test)**: AC 2 is shown by a scratch-copy probe (§5). No permanent
    test pins counts or adds dummy files (owner: no count-pin tests, no tests pinned to docs).
*   **Decision D6 (no docs change)**: no docs page or `CLAUDE.md` states a count or one of these test names (grep
    over `*.md` outside `docs/specs/plans`). No docs task.
*   **Decision D7 (size log skipped)**: estimated code-length change ≤ 2 % (estimate: 0 %, test-only story; no program,
    library or ROM source changes). No `code_size.py` step.
*   **Decision D8 (tasks split on the build line)**: T1 holds the unit modules (no build). T2 holds the e2e modules
    (build first). They share no file, so they run in parallel.
*   **Assumption A1 (deviates from AC 3)**: AC 3's "the full suite stays green" is not run in this story. Owner rule
    (#299, 2026-12-09, permanent for all `/grind` runs): never the full suite. The gate is
    `python3 run_tests.py --group unit` + `python3 run_tests.py --group e2e --changed origin/master --tier quick` + the
    changed e2e modules run whole. CI runs the full set on master. The PR must flag this deviation. Not blocking:
    the owner rule settles it.
*   **Assumption A2 (AC 1 location)**: AC 1's list lives in this plan (§2.5) and is copied into the PR body, never in
    a test (owner: no tests that parse docs). Not blocking: settled by the AC text and the owner rule.
*   **Assumption A3 (the area of the bcc64 tool modules)**: AC 2's "new library routine" is read as a routine in a
    bdos library module (`src/bdos/*a.basm`) **and** in a bcc64 asm module (`src/bcc64/*a.basm`). Both tables had the
    same exact-inventory pin, so both are rewritten (the conservative, wider reading). Not blocking.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| New counts in rewritten tests | none | Owner rule: no count-pin tests of growing sets | every rewritten test |
| Hand routine tables | lower bound (listed ⊆ exported), sections = globals | D2 | `test_bdos_modules.py`, `test_bcc64_modules.py` |
| Kept exact value | assertion unchanged + one comment line naming the contract | D4, owner ask in #205 | each "keep, comment" row of §2.5 |
| AC 2 proof | scratch-copy probe, nothing committed | D5 | §5 |
| Test runs | unit group + `--group e2e --changed origin/master --tier quick` + changed e2e modules whole; never the full suite | A1, owner #299 | §5, T1/T2 DoD |
| Code size | not measured (0 % estimate) | D7, owner #158 | — |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Unit suites: rewrite the count and inventory pins, comment the kept contracts, run the AC 2 probe | — | `Medium` |
| `T2` | e2e disc suites: delete the duplicate exact-catalog tests, rewrite the utils rule, comment the kept layouts | — | `Low` |

### T1 — Unit suites: rewrite the count and inventory pins, comment the kept contracts, run the AC 2 probe

*   **Goal**: The unit-level count and exact-inventory pins of §2.5 test the rule instead (§2.4 rewrite rules). Kept
    exact values carry a one-line contract comment. Adding an e2e module (also a slow one), a bcc64 tool header or a
    bdos/bcc64 module routine breaks none of the unit modules.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`: test design judgment (rules that still catch a real loss), several files.
*   **Pointers**: `src/tests/test_bdos_modules.py`, `src/tests/test_bcc64_modules.py`, `src/tests/test_bcc64_headers.py`,
    `src/tests/test_areas.py`, `src/bc/tests/bc_ir_ops_tests.py`, `src/tests/test_bc818x_isa.py`,
    `src/bc64/tests/test_cpu_isa.py`, `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py`, `src/tests/test_bof.py`,
    `src/bc81asmc/tests/bc81asmc_obj_tests.py`, `src/tests/test_run_tests.py`, `scripts/tests/test_code_size.py`.
    Sources of truth (read only): `scripts/code_size.py` (`discover`), `src/*.bddmanifest`, `run_tests.py`
    (`build_suites`, `filter_suites`),
    `src/tests/e2e_areas.py` (`happy_ids`, `HAPPY`), `src/bc/bc_ir.py` (`BINARY_OPERATORS`), `src/bdos/*a.basm`,
    `src/bcc64/*a.basm`, `src/bc818x_isa.py`.
*   **Definition of Done**:
    *   Every "rewrite" row of §2.5 in these files checks the rule of §2.4 and contains no new count or exact
        inventory of a growing set. A test whose name states a count (`test_there_are_30_routines`) is renamed to
        its rule.
    *   The `test_bdos_modules.py` docstring no longer states a routine count.
    *   Each "keep, comment" row of §2.5 in these files has exactly one added comment line at the pinned value naming
        the contract. The assertion is unchanged.
    *   No production source, `e2e_areas.py`, `e2e_harness.py`, docs page or `CLAUDE.md` is changed.
    *   The AC 2 probe of §5 has been run in a scratch copy (never in the worktree), passes, and its result (the
        commands and the OK lines) is reported. Nothing from the probe is committed.
    *   Must run, in the foreground, from the repo root: `python3 run_tests.py --group unit < /dev/null` (green). Never
        the full suite. Never `git stash`.
*   **Tests expected**: unit layer only. No new test files. The rewritten tests must still fail on a real loss (a
    listed routine removed from its module, a section left unexported, a bcc64 header without its `.b`, an empty
    header glob, a duplicate `.global` in a bcc64 module, a `HAPPY` id missing from its module's `happy_ids`, an
    operator missing from the expected template table, a missing negated-`jrx` combination, a bdos disc program
    that discovery misses). The agent checks this by a temporary local mutation and reverts it.
*   **Tests to modify**:
    *   `src/tests/test_bdos_modules.py :: BdosModulesTests.test_there_are_30_routines` — count pin of a growing set; rewrite to "no routine listed twice" (AC 2, D2).
    *   `src/tests/test_bdos_modules.py :: BdosModulesTests.test_every_module_assembles_to_an_object_of_global_f_sections` — exact section inventory; rewrite to listed ⊆ sections, sections = globals (AC 2, D2).
    *   `src/tests/test_bcc64_modules.py :: Bcc64ModulesTests.test_each_module_exports_exactly_its_routines_each_in_its_own_section` — exact export inventory; rewrite to the lower-bound rule (AC 2, D2, A3).
    *   `src/tests/test_bcc64_modules.py :: Bcc64ModulesTests.test_every_module_assembles_to_an_object_of_global_f_sections` — exact section inventory; rewrite (AC 2, D2, A3).
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — exact header list; rewrite to non-empty glob + every header has its `.b` (AC 2).
    *   `src/tests/test_areas.py :: MapTests.test_happy_ids_of_a_module` — `len(...) == 5` and real-module examples pin a growing `HAPPY`; rewrite to the membership + completeness rule (AC 2).
    *   `src/tests/test_areas.py :: MapTests.test_assembler_has_no_e2e_module` — pins an empty area that a new e2e module fills; rewrite on a synthetic module list (AC 2).
    *   `src/tests/test_run_tests.py :: SelectionTests.test_group_filtering` — repeats the live suite inventory; rewrite to derive membership from `build_suites()` (AC 1 review, no-count-pin rule).
    *   `scripts/tests/test_code_size.py :: RepoCheck.test_repo_discovers_the_known_programs` — counts 13 bdos / 5 code programs; rewrite to discovery rules (AC 1 review, no-count-pin rule).
    *   `src/bc/tests/bc_ir_ops_tests.py :: TemplateTests.test_binary_operator_templates` — `len(expected) == 17`; replace with consistency to `bc_ir.BINARY_OPERATORS` (AC 1 review, owner no-count-pin rule).
    *   `src/tests/test_bc818x_isa.py :: FormTableTests.test_form_count_per_family` — comment only: frozen bc8183 form table / `.BAI` ids (AC 1, D4).
    *   `src/tests/test_bc818x_isa.py :: OpcodeTests.test_each_nibble_has_exactly_one_group_name` — comment only: 4-bit opcode nibble space (AC 1, D4).
    *   `src/tests/test_bc818x_isa.py :: FormTableTests.test_only_the_short_alias_is_not_emitted` — comment only: frozen ISA form table (AC 1, D4).
    *   `src/bc64/tests/test_cpu_isa.py :: CpuIsaTests.test_decode_table_is_the_isa_opcode_table` — comment only: 16-nibble decode table (AC 1, D4).
    *   `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py :: NegatedJrxTests.test_negated_jrx_decodes_with_the_right_length` — count of a generated test matrix; replace with "every combination present" (AC 1 review, no-count-pin rule).
    *   `src/tests/test_bof.py :: HelloTests.test_hello_exact_bytes` — comment only: frozen BOF v1 `HELLO.O` = 99 bytes (AC 1, D4).
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestHello.test_doc07_hello_o_byte_exact` — comment only: same frozen example (AC 1, D4).
    *   `src/tests/test_run_tests.py :: SelectionTests.test_suite_order_and_groups` — comment only: `run_tests.py` suite contract (AC 1, D4).

### T2 — e2e disc suites: delete the duplicate exact-catalog tests, comment the kept layouts

*   **Amended in**: `A1` (new tests: catalog names unique on `bcc.bdd`, `utils.bdd` and `os.bdd`).
*   **Goal**: The two exact-catalog e2e tests that mostly duplicate the manifest checks are gone. The utils.bdd
    exact-catalog test becomes the "no system utility on utils.bdd" rule (§2.4). The one rule only the exact lists
    checked, no repeated catalog name, is kept as new rule tests (§2.4 "Catalog names unique", A1). The kept
    disc-layout values carry a one-line contract comment.
*   **Depends on**: `—`.
*   **Complexity**: `Low`: deletions, comments and three small rule tests, all fixed by §2.4/§2.5.
*   **Pointers**: `src/tests/test_e2e_bcc_disc.py`, `src/tests/test_e2e_utils_disc.py`,
    `src/tests/test_e2e_bdos_format_quick.py`. Reference: `src/tests/test_e2e_disc.py` (`check_disc_structure`,
    `DiscStructureTests.test_os_bdd_matches_manifest`), `src/*.bddmanifest`.
*   **Definition of Done**:
    *   The two "delete" rows of §2.5 are removed. Every helper they alone used and that is now unused goes too.
    *   The utils.bdd rewrite reads the system utilities from `disc.bddmanifest` (the `.PRG` entries with `S`) and
        lists no program name in the test. `HELLOWRD.PRG` (on both discs, no `S`) does not trip it.
        Helpers other modules import (e.g. `test_e2e_utils_disc._bytes_of`, imported by `test_e2e_bcc_disc`) stay.
    *   Each "keep, comment" row of §2.5 in these files has exactly one added comment line at the pinned value naming
        the contract (work disc = system files only, #129; 1856 = 2048 − 192 allocatable sectors; quick format keeps
        the three system entries). The assertion is unchanged.
    *   No `HAPPY` id names a deleted test (none does today; `e2e_areas.py` is not touched).
    *   (A1) New tests check the "Catalog names unique" rule of §2.4: for `bcc.bdd` in `test_e2e_bcc_disc.py`
        (`BccDiscStructureTests`), and for `utils.bdd` and `os.bdd` in `test_e2e_utils_disc.py` (where the os.bdd
        exact list lived). Each takes the names from the built image's catalog and from that disc's manifest plan
        (`bcc.bddmanifest`, `utils.bddmanifest`, `disc.bddmanifest`). It lists no file name and pins no count.
        `check_disc_structure` and `test_e2e_disc.py` stay unchanged. No existing test is changed for this.
    *   (A1) Mutation evidence, reported: on an in-memory copy of a built image, a second catalog entry with a
        manifest name is added (a copy of a real entry, same number, shorter, placed just before the real one). It
        still passes `check_disc_structure` and fails the new rule. The worktree and the built discs are not changed.
    *   Must run, in the foreground, from the repo root: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`
        (this builds the pipeline first), then the changed modules whole:
        `cd src && python3 -m unittest tests.test_e2e_bcc_disc tests.test_e2e_utils_disc tests.test_e2e_bdos_format_quick`
        (green). Never the full suite. Never `git stash`.
*   **Tests expected**: e2e layer. New tests only for the "Catalog names unique" rule (A1): one each for bcc.bdd,
    utils.bdd and os.bdd, or one per module that checks its discs. They must fail on a repeated catalog name that
    `check_disc_structure` lets through. The remaining manifest checks (`test_bcc_bdd_matches_manifest`,
    `test_utils_bdd_matches_manifest`, `test_e2e_disc` `test_os_bdd_matches_manifest`) still pass and still cover
    the catalog name set and order.
*   **Tests to modify**:
    *   `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — delete: duplicates `test_bcc_bdd_matches_manifest` (AC 1, D3).
    *   `src/tests/test_e2e_utils_disc.py :: UtilsDiscStructureTests.test_catalog_is_exactly_boot_catalog_system_texted_calc_hellowrd_theodore` — exact catalog list; rewrite to "no `S`-attribute program of `disc.bddmanifest` is on utils.bdd" (AC 1, AC 3 no lost rule).
    *   `src/tests/test_e2e_utils_disc.py :: UtilsDiscStructureTests.test_os_bdd_catalog_is_exactly_the_system_utilities` — delete: duplicates `test_e2e_disc.DiscStructureTests.test_os_bdd_matches_manifest` (AC 1, D3).
    *   `src/tests/test_e2e_bcc_disc.py :: WorkDiscTests.test_catalog_is_exactly_the_three_system_files` — comment only: owner-fixed work disc layout (AC 1, D4).
    *   `src/tests/test_e2e_bcc_disc.py :: WorkDiscTests.test_work_bdd_has_all_data_sectors_free` — comment only: disc geometry (AC 1, D4).
    *   `src/tests/test_e2e_bdos_format_quick.py :: BdosFormatQuickSystemDiscTests.test_quick_format_keeps_exactly_the_system_entries` — comment only: the three fixed system entries (AC 1, D4).

---

## 5. Verification

*   **Build**: none for T1. For T2, `run_tests.py --group e2e …` builds the pipeline itself (since #90 build outputs
    are ignored, so build before any e2e run).
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`: all green.
*   **e2e**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, then the changed e2e
    modules whole: `cd src && python3 -m unittest tests.test_e2e_bcc_disc tests.test_e2e_utils_disc tests.test_e2e_bdos_format_quick`.
    **No full suite** (A1: deviates from AC 3; CI runs the full set on master; flag this in the PR).
*   **AC 2 probe (scratch copy, nothing committed)**:
    1.  Copy the tracked tree into a fresh folder in the session scratchpad (e.g. `git ls-files` piped into `tar`,
        unpacked there). Never edit the worktree for the probe.
    2.  In the copy, add: (a) a dummy e2e module `src/tests/test_e2e_probe_dummy.py` with one trivial test, mapped in
        `MODULE_AREA` and listed in `SLOW` in the copy's `e2e_areas.py`, and a second dummy module
        `src/tests/test_e2e_probe_asm.py` mapped to the `assembler` area with its own `HAPPY` id (the first assembler
        e2e module); (b) a dummy bcc64 tool header
        `src/bcc64/probe.h` with a `probe.b` that starts with `#include probe.h` (80-character source rules kept);
        (c) one dummy routine (its own `.sect F_x`, `.global F_x`, label and `ret`) in a bdos module (e.g.
        `src/bdos/stda.basm`) and one in `src/bcc64/basma.basm`, not added to the hand tables.
    3.  From the copy's `src/`, run `python3 -m unittest tests.test_areas tests.test_run_tests tests.test_run_tests_e2e_options tests.test_bcc64_headers tests.test_bcc64_modules tests.test_bdos_modules tests.test_source_line_rules`:
        all OK. Optional baseline: the same probe on an untouched copy of `origin/master` shows the old pins failing
        (`test_modules_exist`, both module object/export tests).
    4.  Report the commands and the OK lines in the PR body as the AC 2 evidence.
*   **Observable behaviour**: the PR body holds the §2.5 table (AC 1), the probe result (AC 2) and the AC 3 deviation
    note (A1).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal story; every §2.5 row names `file :: Class.test` checked on master `0412f50` |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1–A3 are settled by owner rules or the AC text and are not blocking, so no OQ |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1 and T2 share no file |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | No toggle, no infra |

**Self-review note**: The sweep was grep-driven over all 276 tracked test files (§2.4 lists the patterns). Most hits
are counts of a test's own output or fixtures, and those are not flagged. Verified on master: the `len(SLOW) == 8` pin is
gone; the issue's proposed SLOW rule (pin or happy id) does not hold (24/31), so it is not added; `check_disc_structure`
checks the name set, the entry numbers/starts and the boot position, so the exact-catalog tests are duplicates except for
a repeated catalog name, which the helper lets through (corrected in A1; new rule tests in T2);
none of the deleted tests is a `HAPPY` id; no docs page names these tests or counts. Extra care for T1: the
lower-bound rewrites must still catch a removed listed routine and an unexported section. Check it with a temporary
mutation, then revert. Extra care for T2: `test_e2e_bcc_disc` imports `_bytes_of` from `test_e2e_utils_disc`, so keep it.
Cross-family review: 8 accepted (one of them in part: the goldens and the `ED` marker are now in the review table, but they stay unchanged and go to #319 as a note), 1 rejected.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A0 | — | — | Initial plan |
| A1 | wrong-fact (verifier, round 2): deleting the bcc.bdd and os.bdd exact-catalog tests loses the duplicate-name check, because `check_disc_structure` collapses repeated names and allows equal entry numbers | accepted. Checked on the live code: the helper keys rows by name in a map and compares sets, its number check allows ties, and a shorter same-number copy placed before the real entry keeps the ends rising. No other test rejects a repeated catalog name (`ftool_mkdisc` rejects one only in the manifest). The rewritten utils.bdd test lost the same check. AC 3 (no coverage of a real rule lost) applies. | §2.3 helper row corrected; §2.4 Delete rule corrected + new rule "Catalog names unique" (bcc.bdd, utils.bdd, os.bdd; names from catalog and manifest, no count, no list); §2.5 delete reasons; D3; T2 amended (goal, DoD, tests expected, mutation evidence; `Tests to modify` unchanged, helper unchanged); §6 note. Status stays FINAL. |
