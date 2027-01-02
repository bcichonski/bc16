"""Area map of the end-to-end tests: which module belongs to which area, which tests
make up the happy-path tier, and which e2e modules (and so which areas) a changed path selects.

Standard library only and loadable by file path (importlib); never imported as a
package. Command line (used by CI and by the /grind planner):

    python3 src/tests/e2e_areas.py changed --base <sha> --head <sha>
    python3 src/tests/e2e_areas.py modules --paths <path> [<path> ...]
    python3 src/tests/e2e_areas.py modules --base <sha> --head <sha>
    python3 src/tests/e2e_areas.py list

`changed` prints a compact sorted JSON array of the areas whose e2e tests must run
for the diff base..head: the areas of the selected modules (only areas that have e2e
modules). `modules` prints the compact sorted JSON array of the selected e2e modules.
A base that is empty, all zeros or not a commit of this clone yields every area (every
module).

Selection (#319): a path selects the e2e modules that exercise it, by the declarations in
MODULE_USES (programs run, discs inspected, data pins, sources built, boot flag) and the
source closure of the bdos/bcc64 sources (object-mode semantics of `bc --obj`, computed
from the sources at selection time). Global paths select every module; docs and unit tests
select none; a changed helper in src/tests selects the e2e modules that import it.
"""
import argparse
import ast
import fnmatch
import glob
import json
import os
import posixpath
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))

# Named after the doc pages 01..06.
AREAS = ("emulator", "assembler", "compiler", "bcos", "bdos", "bcc64")

# Every e2e module (module name without the "tests." prefix) belongs to exactly one area.
MODULE_AREA = {
    "test_e2e_harness": "emulator",
    "test_e2e_machine_profiles": "emulator",
    "test_e2e_stack_marks": "emulator",
    "test_e2e_rom_protect": "emulator",
    "test_e2e_toolchain": "compiler",
    "test_e2e_return": "compiler",
    "test_e2e_frame": "compiler",
    "test_e2e_bc8186_exec": "compiler",
    "test_e2e_div_zero": "compiler",
    "test_e2e_blocks": "compiler",
    "test_e2e_conditions": "compiler",
    "test_e2e_precedence": "compiler",
    "test_e2e_blink": "compiler",
    "test_e2e_placement": "compiler",
    "test_e2e_bc_obj": "compiler",
    "test_e2e_bcos": "bcos",
    "test_e2e_rom": "bcos",
    "test_bc64_smoke": "bdos",
    "test_e2e_boot_reads": "bdos",
    "test_e2e_bdos": "bdos",
    "test_e2e_bdos128": "bdos",
    "test_e2e_bank": "bdos",
    "test_e2e_bdos_args": "bdos",
    "test_e2e_bdos_chain": "bdos",
    "test_e2e_bdos_cmdtable": "bdos",
    "test_e2e_bdos_format": "bdos",
    "test_e2e_bdos_format_quick": "bdos",
    "test_e2e_bdio_buffered": "bdos",
    "test_e2e_bdio_errors": "bdos",
    "test_e2e_bdos_fatal": "bdos",
    "test_e2e_bdio_fdelete": "bdos",
    "test_e2e_alloc_gap": "bdos",
    "test_e2e_double_sided": "bdos",
    "test_e2e_rm_alloc": "bdos",
    "test_e2e_ls_free": "bdos",
    "test_e2e_memory_layout": "bdos",
    "test_e2e_layout_refusal": "bdos",
    "test_e2e_web": "emulator",  # the web console, WebMachine (docs/01-emulator.md; #319 wrong-area)
    "test_e2e_compile_cycles": "bdos",
    "test_e2e_disc": "bdos",
    "test_e2e_utils_disc": "bdos",
    "test_e2e_bcc_disc": "bdos",
    "test_e2e_bcc_work": "bdos",
    "test_e2e_search_path": "bdos",
    "test_e2e_upchar_z": "bcos",  # bcOS upchar (docs/04-bcos.md; #319 wrong-area)
    "test_e2e_layout_shift": "bdos",
    "test_e2e_random": "bdos",
    "test_e2e_printf": "bdos",
    "test_e2e_ftool_text": "bdos",
    "test_e2e_texted": "bdos",
    "test_e2e_texted_banks": "bdos",
    "test_e2e_texted_commands": "bdos",
    "test_e2e_texted_disc_full": "bdos",
    "test_e2e_write_error": "bdos",
    "test_e2e_geometry": "bdos",
    "test_e2e_linear_sectors": "bdos",
    "test_e2e_texted_flows": "bdos",
    "test_e2e_calc": "bdos",
    "test_e2e_theodore": "bdos",
"test_e2e_stdmem": "bdos",
    "test_e2e_shared_modules": "bcc64",
    "test_e2e_basm_cli": "bcc64",
    "test_e2e_basm_parse": "bcc64",
    "test_e2e_basm_errors": "bcc64",
    "test_e2e_basm_frame": "bcc64",
    "test_e2e_basm_bc8186_agreement": "bcc64",
    "test_e2e_basm_af_pairs": "bcc64",
    "test_e2e_basm_obj": "bcc64",
    "test_e2e_basm_obj_forms": "bcc64",
    "test_e2e_basm_obj_forms_all": "bcc64",
    "test_e2e_basm_obj_fixkinds": "bcc64",
    "test_e2e_basm_obj_runtime": "bcc64",
    "test_e2e_basm_obj_addr": "bcc64",
    "test_e2e_basm_parts": "bcc64",
    "test_e2e_basm_lib_1": "bcc64",
    "test_e2e_basm_lib_2": "bcc64",
    "test_e2e_basm_lib_3": "bcc64",
    "test_e2e_basm_lib_4": "bcc64",
    "test_e2e_basm_lib_5": "bcc64",
    "test_e2e_basm_lib_6": "bcc64",
    "test_e2e_basm_prea": "bcc64",
    "test_e2e_basm2_errors": "bcc64",
    "test_e2e_basm2_order": "bcc64",
    "test_e2e_basm2_forms_generated": "bcc64",
    "test_e2e_basm_assert": "bcc64",
    "test_e2e_basm_workflow": "bcc64",
    "test_e2e_basm_user_errors": "bcc64",
    "test_e2e_basm_disc_headers": "bcc64",
    "test_e2e_basm_disc_tools": "bcc64",
    "test_e2e_bcc64_blink": "bcc64",
    "test_e2e_bcc64_bcc_errors": "bcc64",
    "test_e2e_bcc64_bcc_chain": "bcc64",
    "test_e2e_bcc64_pre_hash": "bcc64",
    "test_e2e_bcc64_blink_errors": "bcc64",
    "test_e2e_bcc64_blink_link": "bcc64",
    "test_e2e_bcc64_blink_placement": "bcc64",
    "test_e2e_bcc64_blink_bdos": "bcc64",
    "test_e2e_bcc64_blink_basm2": "bcc64",
    "test_e2e_bcc64_blink_basm": "bcc64",
    "test_e2e_bcc64_bcc_smoke": "bcc64",
    "test_e2e_bcc64_bcc_hello": "bcc64",
    "test_e2e_bcc64_bcc_corpus_libs_1": "bcc64",
    "test_e2e_bcc64_bcc_corpus_libs_2": "bcc64",
    "test_e2e_bcc64_bcc_corpus_libs_3": "bcc64",
    "test_e2e_bcc64_bcc_corpus_programs_1": "bcc64",
    "test_e2e_bcc64_bcc_corpus_programs_2": "bcc64",
    "test_e2e_bcc64_bcc_corpus_programs_3": "bcc64",
    "test_e2e_bcc64_bcc_corpus_texted": "bcc64",
    "test_e2e_bcc64_bcc_join": "bcc64",
    "test_e2e_bcc64_placement": "bcc64",
    "test_e2e_bcc64_bcc_parts": "bcc64",
    "test_e2e_bcc64_bcc2_smoke": "bcc64",
    "test_e2e_bcc64_bcc2_hello": "bcc64",
    "test_e2e_bcc64_bcc2_probe": "bcc64",
    "test_e2e_bcc64_bcc2_corpus_libs": "bcc64",
    "test_e2e_bcc64_bcc2_corpus_programs_1": "bcc64",
    "test_e2e_bcc64_bcc2_corpus_programs_2": "bcc64",
    "test_e2e_bcc64_bcc2_corpus_texted": "bcc64",
    "test_e2e_bcc64_bcc2_errors": "bcc64",
    "test_e2e_bcc64_bcc3_smoke": "bcc64",
    "test_e2e_bcc64_bcc3_forms": "bcc64",
    "test_e2e_bcc64_bcc3_hello": "bcc64",
    "test_e2e_bcc64_bcc3_probe": "bcc64",
    "test_e2e_bcc64_bcc3_corpus_libs": "bcc64",
    "test_e2e_bcc64_bcc3_corpus_programs_1": "bcc64",
    "test_e2e_bcc64_bcc3_corpus_programs_2": "bcc64",
    "test_e2e_bcc64_bcc3_corpus_texted": "bcc64",
    "test_e2e_bcc64_bcc3_errors": "bcc64",
    "test_e2e_bcc64_bcc3_link_1": "bcc64",
    "test_e2e_bcc64_bcc3_link_2": "bcc64",
    "test_e2e_bcc64_bcc3_link_3": "bcc64",
    "test_e2e_bcc64_bcc3_link_4": "bcc64",
    "test_e2e_bcc64_bcc3_session": "bcc64",
}

# Happy-path tier: "module", "module.Class" or "module.Class.test" (module without "tests.").
HAPPY = (
    "test_bc64_smoke",
    "test_e2e_machine_profiles",
    "test_e2e_rom_protect",
    "test_e2e_bdos.BdosShellTests.test_boot_prompt_and_exit",
    "test_e2e_bdos128.Bdos128Tests.test_boot_and_round_trip",
    "test_e2e_bdos.BdosShellTests.test_ls_lists_catalog",
    "test_e2e_bdos.BdosShellTests.test_cat_prints_text_file",
    "test_e2e_bdos.BdosShellTests.test_hellowrd_prints_greeting",
    "test_e2e_bdos.BdosShellTests.test_rm_removes_file_from_ls_and_catalog",
    "test_e2e_disc.DiscStructureTests",
    "test_e2e_disc.DiscSessionTests.test_ls_all_lists_every_file",
    "test_e2e_utils_disc.UtilsDiscStructureTests.test_utils_bdd_matches_manifest",
    "test_e2e_utils_disc.UtilsDiscSessionTests.test_hellowrd_runs_from_b_and_returns_to_b_prompt",
    "test_e2e_bcc_disc.BccDiscStructureTests.test_bcc_bdd_matches_manifest",
    "test_e2e_bcc_work.BccWorkSessionTests.test_texted_cp_ls_rm_from_a_work_on_b",
    "test_e2e_search_path.SearchPathTests.test_ls_from_b_runs_from_a_and_lists_b",
    "test_e2e_calc.CalcTests.test_each_operation",
    "test_e2e_theodore.TheodoreTests.test_seeded_game_north_south_found_bye",
    "test_e2e_texted.TextedRoundTripTests.test_save_restart_load_prints_same_lines",
    "test_e2e_texted_flows.TextedFlowTests.test_startup_banner",
    "test_e2e_bcos.BcosMonitorTests.test_boot_and_unknown_command",
    "test_e2e_bcos.BcosMonitorTests.test_dump_write_print",
    "test_e2e_shared_modules.SharedModulesTests.test_ac1_texted_plain_includes_defines_to_object_file",
    "test_e2e_basm_workflow.BasmWorkflowTests.test_texted_basm_basm2_blink_run",
    "test_e2e_bcc64_blink.BlinkHelloTests.test_blink_hello_equals_blink_py_and_runs",
    "test_e2e_bcc64_bcc_hello.BccHelloTests.test_helloworld_equals_bc_tok_within_12_million_instructions",
    "test_e2e_bcc64_bcc2_hello.Bcc2HelloTests.test_helloworld_chain_equals_bc_ir_within_10_million_instructions",
    "test_e2e_bcc64_bcc3_hello.Bcc3HelloTests.test_helloworld_equals_bc_obj_within_8_million_instructions",
    "test_e2e_bcc64_bcc3_session.Bcc3SessionTests.test_texted_bcc_bcc2_bcc3_blink_hello_within_budgets",
    "test_e2e_bcc64_blink_link.BlinkLinkTests.test_two_modules_main_and_util_equal_blink_py",
    "test_e2e_rom",
    "test_e2e_toolchain",
    "test_e2e_return",
    "test_e2e_blink",
    "test_e2e_placement.PlacementTests.test_overlay_calls",
    "test_e2e_harness.SessionRunnerTests.test_real_boot_returns_output_and_leaves_source_untouched",
    "test_e2e_harness.CatalogTests",
)

# Slow modules (module names, as in MODULE_AREA): 120 s or more run whole on their own (--jobs 1,
# the --timings table; #319 D-14). The quick tier runs only their HAPPY ids (a slow module without
# any is left out); full runs them whole. A new module is not slow until it is listed here by hand.
# test_e2e_shared_modules (about 73 s alone) stays listed: it is the slow module with a HAPPY id
# that the runner tests use as their fixture (#319 T16).
SLOW = (
    "test_e2e_basm_obj_runtime",
    "test_e2e_basm_lib_6",
    "test_e2e_basm_lib_2",
    "test_e2e_basm_lib_4",
    "test_e2e_basm_obj",
    "test_e2e_basm_lib_3",
    "test_e2e_basm_lib_1",
    "test_e2e_shared_modules",
    "test_e2e_bcc64_blink_bdos",
    "test_e2e_bcc64_blink_basm2",
    "test_e2e_bcc64_blink_basm",
    "test_e2e_bcc64_bcc_corpus_libs_1",
    "test_e2e_bcc64_bcc_corpus_libs_2",
    "test_e2e_bcc64_bcc_corpus_libs_3",
    "test_e2e_bcc64_bcc_corpus_programs_1",
    "test_e2e_bcc64_bcc_corpus_programs_2",
    "test_e2e_bcc64_bcc_corpus_programs_3",
    "test_e2e_bcc64_bcc_corpus_texted",
    "test_e2e_bcc64_bcc2_corpus_libs",
    "test_e2e_bcc64_bcc2_corpus_programs_1",
    "test_e2e_bcc64_bcc2_corpus_programs_2",
    "test_e2e_bcc64_bcc2_corpus_texted",
    "test_e2e_bcc64_bcc3_corpus_libs",
    "test_e2e_bcc64_bcc3_corpus_programs_1",
    "test_e2e_bcc64_bcc3_corpus_programs_2",
    "test_e2e_bcc64_bcc3_corpus_texted",
    "test_e2e_bcc64_bcc3_link_1",
    "test_e2e_bcc64_bcc3_link_2",
    "test_e2e_bcc64_bcc3_link_3",
    "test_e2e_basm_bc8186_agreement",
    "test_e2e_basm_frame",
)

# Source pins: the repo paths only one slow module checks. With --changed, the quick tier runs a
# slow module whole when a changed path is one of its pins or is its own test file.
SLOW_PINS = {
    "test_e2e_basm_obj_runtime": ("src/bc/runtime.basm",),
    "test_e2e_basm_lib_1": ("src/bdos/stda.basm",),
    "test_e2e_basm_lib_2": ("src/bdos/stdioa.basm",),
    "test_e2e_basm_lib_3": ("src/bdos/stringsa.basm",),
    "test_e2e_basm_lib_4": ("src/bdos/stdmema.basm", "src/bdos/bdosa.basm", "src/bdos/fddtesta.basm"),
    "test_e2e_basm_lib_6": ("src/bdos/bdioa.basm", "src/bdos/bdioh.h"),
}

# Path rules, first match wins per path. Each rule: (fnmatch patterns, areas); NONE selects no
# module, ALL (a global path, §2.4.4 rule 2 of #319) selects every module. "*" in fnmatch also
# matches "/", so "dir/*" covers a whole subtree. The bdos and bcc64 sources, the disc manifests and
# src/tests are not in RULES: they select modules by the declarations below (SOURCE_PATHS).
NONE = ()
ALL = AREAS
_E2E_INFRA = ("src/tests/e2e_harness.py", "src/tests/e2e_areas.py", "src/tests/__init__.py")

RULES = (
    (("docs/*", "*.md", "LICENSE", "bc/*", "scripts/*", ".github/workflows/release.yml",
      ".github/workflows/pages.yml", "src/bc/code_size.csv"), NONE),
    (("src/bc64/tests/*", "src/bc/tests/*", "src/bc81asmc/tests/*"), NONE),
    # the web console page (#279): no e2e test exercises it, so its edits select no area
    (("src/web/*",), NONE),
    (_E2E_INFRA, ALL),
    (("run_tests.py", "pyproject.toml", ".github/workflows/tests.yml",
      "src/bc64/testdata/*",
      "src/buildos", "src/buildtools", "src/buildapps", "src/buildasm", "src/makedisc", "src/bcc",
      # the object-mode build: compile + link script, the linker and the object format (#126)
      "src/bcl", "src/blink.py", "src/bof.py",
      "src/ftool", "src/ftool*.py",
      # the emulator, the assembler with bcOS, the compiler and its runtime
      "src/bc64.py", "src/bc64/*", "src/bc81asmc/*", "src/bc/*"), ALL),
)

# Paths that select modules by the declarations (§2.4.4 rules 3-6); any other path no rule knows
# is global.
SOURCE_PATHS = ("src/bdos/*", "src/bcc64/*", "src/*.bddmanifest")

# The discs (file name in src/) and the manifest each is built from.
DISC_MANIFESTS = {
    "os.bdd": "src/disc.bddmanifest",
    "utils.bdd": "src/utils.bddmanifest",
    "bcc.bdd": "src/bcc.bddmanifest",
    "basm.bdd": "src/basm.bddmanifest",
    "work.bdd": "src/work.bddmanifest",
}
# Program stems (disc file names map to sources through the manifests) are looked up here, in order.
PROGRAM_DIRS = ("src/bdos", "src/bcc64")
# Where a bare #include / #link name is looked up after the including file's own folder (§2.4.5).
SOURCE_DIRS = ("src/bdos", "src/bcc64", "src/bc")
# BDOS.SYS (kernel, installer, common code, page 0) and its loader: the boot closure
BOOT_SOURCES = ("src/bdos/boot.basm", "src/bdos/bdos.b", "src/bdos/bc128/bdosinst.basm",
                "src/bdos/bc128/bdoscom.basm", "src/bdos/bc128/bdos7.basm")


def _uses(programs=(), discs=(), pins=(), builds=(), boots=True, every=False):
    """One module's declaration (§2.4.4 of #319).

    programs: stems of the programs it runs (src/bdos/<stem>.b or src/bcc64/<stem>.b); a change in a
      program's source closure selects the module.
    discs: discs it inspects (catalog, structure, layout, headers or every file): selected by the manifest
      and by the source closure of every file built onto the disc.
    pins: repo paths or fnmatch globs it reads as test input (corpus files).
    builds: repo paths of sources it builds itself (on the host or the BC64): their closure selects it.
    boots: it boots bdos (BDOS.SYS), so the boot closure selects it; False for bcOS-only sessions.
    every: it depends on every source (selected by every path the declarations decide).
    """
    return {"programs": tuple(programs), "discs": tuple(discs), "pins": tuple(pins),
            "builds": tuple(builds), "boots": boots, "every": every}


_OS = "os.bdd"
_UTILS = "utils.bdd"
_BCC = "bcc.bdd"
_BASM = "basm.bdd"
_WORK = "work.bdd"
_E2E_DATA = "src/bc64/testdata/e2e/"
_HEADERS = ("src/bdos/*.h",)  # the library headers a B or assembler source on the BC64 #includes
_TESTB = ("src/bdos/testb.sectors",)  # TEST.B on os.bdd
_SHELL_LIBS = ("src/bdos/std.b", "src/bdos/bdosh.b", "src/bdos/stdio.b")  # a host-built test program's includes
_BASM_PASSES = ("basm", "basm2")
_WORK_DISC = (DISC_MANIFESTS[_WORK],)  # the empty work disc is the base image of drive B: its manifest is an input
_UTILS_DISC = (DISC_MANIFESTS[_UTILS],)  # the utils disc copied as the drive B image of a temporary session disc


def _reads_work(uses):
    """The declaration plus the manifest of work.bdd as a pin: the module copies the empty work disc as drive B."""
    return dict(uses, pins=uses["pins"] + _WORK_DISC)


def _bcc_corpus(tool, *stems):
    """A BCC/BCC2/BCC3 identity module: it runs the tool on the sources of the stems (and the headers)."""
    return _uses(programs=(tool,), pins=tuple("src/bdos/%s.b" % s for s in stems) + _HEADERS + _WORK_DISC)


def _bcc3_link(*stems, via_bcc3=False):
    """A link-on-the-BC64 module: BLINK links the programs of the stems from the host objects of their sources.

    via_bcc3: BCC3 compiles them (and their libraries) on the BC64 first, so BCC3 and the headers count too.
    """
    builds = tuple("src/bdos/%s.b" % s for s in stems)
    if via_bcc3:
        return _uses(programs=("bcc3", "blink"), builds=builds, pins=_HEADERS)
    return _uses(programs=("blink",), builds=builds)


def _basm_lib(*stems):
    """A BASM library-module module: basm + basm2 assemble src/bdos/<stem>.basm (and the headers it includes)."""
    return _uses(programs=_BASM_PASSES, builds=tuple("src/bdos/%s.basm" % s for s in stems))


# Every e2e module declares what it exercises (§2.4.4 rules 3-6). A module missing here depends on
# every source (rule 8), and test_areas fails for it.
MODULE_USES = {
    # emulator
    "test_e2e_harness": _uses(programs=("ls", "cat", "helloworld"), discs=(_OS,), pins=_TESTB),
    "test_e2e_stack_marks": _uses(programs=("ls",)),
    # boots the frozen legacy disc (src/bc64/testdata/legacy, global), never a built bdos
    "test_e2e_machine_profiles": _uses(boots=False),
    "test_e2e_rom_protect": _uses(programs=("ls", "cat", "cp", "rm", "texted"), discs=(_OS, _UTILS), pins=_TESTB),
    # the hot swap checks file names in the catalogs of utils.bdd, work.bdd and bcc.bdd (names only, never
    # sizes or contents): their manifests are its pins
    "test_e2e_web": _uses(programs=("ls", "texted", "calc"),
                          pins=tuple(DISC_MANIFESTS[d] for d in (_UTILS, _WORK, _BCC))),
    # compiler: host-built programs run on a copy of os.bdd
    "test_e2e_toolchain": _uses(programs=("ls",), builds=(_E2E_DATA + "toolchain_prog.b",)),
    "test_e2e_return": _uses(builds=(_E2E_DATA + "return_prog.b",)),
    "test_e2e_frame": _uses(builds=_SHELL_LIBS),
    "test_e2e_bc8186_exec": _uses(builds=_SHELL_LIBS),
    "test_e2e_div_zero": _uses(programs=("ls",), builds=_SHELL_LIBS),
    "test_e2e_blocks": _uses(builds=_SHELL_LIBS),
    "test_e2e_conditions": _uses(builds=_SHELL_LIBS),
    "test_e2e_precedence": _uses(builds=_SHELL_LIBS),
    "test_e2e_blink": _uses(),  # an assembly-only program and the runtime (global)
    "test_e2e_placement": _uses(builds=_SHELL_LIBS + ("src/bdos/bank.b",), discs=(_OS,)),
    "test_e2e_bc_obj": _uses(builds=("src/bdos/std.b", "src/bdos/stdio.b", "src/bdos/helloworld.b")),
    # bcos: the monitor and the ROM, no floppy
    "test_e2e_bcos": _uses(boots=False),
    "test_e2e_rom": _uses(boots=False),
    "test_e2e_upchar_z": _uses(programs=("cp", "cat", "helloworld"), discs=(_OS,)),
    # bdos: the shell, the tools and the apps on the system and utilities discs
    "test_bc64_smoke": _uses(programs=("ls", "cat", "helloworld"), discs=(_OS,), pins=_TESTB),
    "test_e2e_boot_reads": _uses(pins=(DISC_MANIFESTS[_OS],) + _WORK_DISC),
    "test_e2e_bdos": _uses(programs=("ls", "cp", "rm", "cat", "helloworld", "format"),
                           discs=(_OS,), pins=_TESTB),
    "test_e2e_bdos128": _uses(programs=("ls", "helloworld", "cp", "rm"), discs=(_OS,),
                              builds=_SHELL_LIBS,
                              pins=_TESTB),
    "test_e2e_bdos_args": _uses(programs=("ls", "cp", "rm", "cat", "cha", "helloworld"), discs=(_OS, _UTILS)),
    "test_e2e_bdos_chain": _uses(builds=_SHELL_LIBS, discs=(_OS,)),
    "test_e2e_bank": _uses(builds=_SHELL_LIBS + ("src/bdos/bank.b",),
                           discs=(_OS,)),
    "test_e2e_bdos_cmdtable": _uses(programs=("ls", "cp", "rm", "cat", "cha", "format"), discs=(_OS, _UTILS)),
    "test_e2e_bdos_format": _uses(programs=("ls", "cp", "rm", "cat", "cha", "format", "helloworld"),
                                  discs=(_OS, _UTILS)),
    "test_e2e_bdos_format_quick": _uses(programs=("ls", "cp", "rm", "cat", "cha", "format", "helloworld"),
                                        discs=(_OS, _UTILS)),
    "test_e2e_bdio_buffered": _uses(builds=(_E2E_DATA + "bdio_buffered_prog.b",), discs=(_OS,)),
    "test_e2e_bdio_errors": _uses(programs=("cat", "cha", "helloworld"), discs=(_OS,)),
    # its bdio-service program also includes random.b (it calls random() to reach bdos's bdio_random)
    "test_e2e_bdos_fatal": _uses(programs=("ls",), builds=_SHELL_LIBS + ("src/bdos/random.b",), discs=(_OS,)),
    "test_e2e_bdio_fdelete": _uses(programs=("ls", "cat", "helloworld"), builds=_SHELL_LIBS, discs=(_OS,)),
    "test_e2e_alloc_gap": _uses(programs=("ls", "cp", "rm", "cat", "helloworld"), discs=(_OS,)),
    "test_e2e_double_sided": _uses(programs=("ls", "cp", "helloworld"), discs=(_OS,)),
    "test_e2e_rm_alloc": _uses(programs=("ls", "cp", "rm", "cat", "helloworld"), discs=(_OS,)),
    "test_e2e_ls_free": _uses(programs=("ls",), discs=(_OS,)),
    "test_e2e_memory_layout": _uses(programs=("ls",), discs=(_OS,),
                                    builds=_SHELL_LIBS + ("src/bdos/stdmem.b",)),
    # also boots the frozen legacy disc (src/bc64/testdata/legacy, global)
    "test_e2e_layout_refusal": _uses(programs=("ls", "helloworld", "texted"), discs=(_OS, _UTILS),
                                     builds=_SHELL_LIBS + ("src/bdos/bdos.b",)),
    "test_e2e_compile_cycles": _uses(programs=("cp", "rm", "cat", "helloworld"), discs=(_OS,)),
    "test_e2e_disc": _uses(programs=("ls", "cp", "rm", "cat", "cha", "format"), discs=(_OS,)),
    "test_e2e_utils_disc": _uses(programs=("ls", "helloworld", "texted", "theodore"), discs=(_OS, _UTILS)),
    # the compiler disc is a bdos topic (D-17 of #319): its inspectors stay in area bdos
    "test_e2e_bcc_disc": _uses(programs=("ls", "texted"), discs=(_OS, _BCC, _BASM, _WORK)),
    "test_e2e_bcc_work": _uses(programs=("ls", "cp", "rm", "texted"), discs=(_BCC, _WORK)),
    "test_e2e_search_path": _uses(programs=("ls", "cp", "format", "helloworld", "texted", "calc"),
                                  discs=(_OS, _UTILS)),
    "test_e2e_layout_shift": _uses(programs=("ls", "helloworld"), discs=(_OS,)),
    "test_e2e_random": _uses(builds=(_E2E_DATA + "random_prog.b",)),
    "test_e2e_printf": _uses(builds=_SHELL_LIBS),
    "test_e2e_ftool_text": _uses(programs=("texted",), discs=(_OS, _UTILS)),
    "test_e2e_texted": _uses(programs=("cat", "texted"), discs=(_OS, _UTILS)),
    "test_e2e_texted_banks": _uses(programs=("texted",), discs=(_OS, _UTILS)),
    "test_e2e_texted_commands": _uses(programs=("ls", "texted"), discs=(_OS, _UTILS)),
    "test_e2e_texted_disc_full": _uses(programs=("rm", "cat", "texted"), discs=(_OS, _UTILS)),
    "test_e2e_write_error": _uses(programs=("ls", "cp"), discs=(_OS,)),
    "test_e2e_geometry": _uses(
        programs=("ls", "helloworld", "cp", "rm", "format"), discs=(_OS,),
        pins=_TESTB + ("src/bdos/bdioh.h", DISC_MANIFESTS[_OS]),
        builds=BOOT_SOURCES + ("src/bc/runtime.basm",) + tuple(
            "src/bdos/" + name for name in (
                "ls.b", "helloworld.b", "cp.b", "rm.b", "format.b", "cha.b",
                "cat.b", "std.b", "stdio.b", "strings.b", "stdmem.b",
                "bdostls.b", "bdosargs.b", "bdosh.b", "bdioh.b", "bdio.b",
                "random.b", "bank.b", "fddtesta.basm"))),
    "test_e2e_linear_sectors": _uses(builds=_SHELL_LIBS, discs=(_OS,)),
    "test_e2e_texted_flows": _uses(programs=("ls", "texted"), discs=(_OS, _UTILS)),
    "test_e2e_calc": _uses(programs=("ls", "helloworld", "calc"), discs=(_OS, _UTILS)),
    "test_e2e_theodore": _uses(programs=("ls", "theodore"), discs=(_OS, _UTILS)),
    "test_e2e_stdmem": _uses(builds=(_E2E_DATA + "stdmem_prog.b",)),
    # bcc64: the shared modules RDR, PRE, BOFW in host-built test programs
    "test_e2e_shared_modules": _uses(programs=("texted",), builds=tuple(
        _E2E_DATA + "shared_modules_%s_prog.b" % n for n in ("rdr", "pre", "preobj", "bofw", "ac1"))),
    # bcc64: the assembler BASM + BASM2 (A = basm.bdd)
    "test_e2e_basm_cli": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_parse": _uses(programs=("basm",)),
    "test_e2e_basm_errors": _uses(programs=("basm",)),
    "test_e2e_basm_frame": _uses(programs=("basm",)),
    "test_e2e_basm_bc8186_agreement": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_af_pairs": _uses(programs=("basm",)),
    "test_e2e_basm_obj": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_obj_forms": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_obj_forms_all": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_obj_fixkinds": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_obj_runtime": _uses(programs=_BASM_PASSES, pins=("src/bc/runtime.basm",)),
    "test_e2e_basm_obj_addr": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_parts": _uses(programs=_BASM_PASSES),
    "test_e2e_basm_lib_1": _basm_lib("stda"),
    "test_e2e_basm_lib_2": _basm_lib("stdioa"),
    "test_e2e_basm_lib_3": _basm_lib("stringsa"),
    "test_e2e_basm_lib_4": _basm_lib("stdmema", "bdosa", "fddtesta"),
    "test_e2e_basm_lib_5": _basm_lib("bdosha"),
    "test_e2e_basm_lib_6": _basm_lib("bdioa"),
    "test_e2e_basm_prea": _uses(
        programs=_BASM_PASSES,
        builds=("src/bcc64/prea.basm", "src/bcc64/basma.basm", "src/bcc64/basm2a.basm")),
    "test_e2e_basm2_errors": _uses(programs=_BASM_PASSES),
    "test_e2e_basm2_order": _uses(programs=_BASM_PASSES),
    "test_e2e_basm2_forms_generated": _uses(programs=("basm2",)),
    "test_e2e_basm_assert": _uses(programs=_BASM_PASSES),
    # links with the host blink.py (global), not with BLINK
    "test_e2e_basm_workflow": _uses(programs=("texted", "basm", "basm2"), pins=_UTILS_DISC),
    "test_e2e_basm_user_errors": _uses(programs=("texted", "basm", "basm2"), pins=_UTILS_DISC),
    "test_e2e_basm_disc_headers": _uses(programs=_BASM_PASSES, pins=("src/bdos/stdio.h",)),
    "test_e2e_basm_disc_tools": _uses(programs=("ls", "cp", "rm", "cat", "basm"), discs=(_BASM,)),
    # bcc64: the linker BLINK (A = bcc.bdd, whose objects it links)
    "test_e2e_bcc64_blink": _reads_work(_uses(programs=("blink",), discs=(_BCC,))),
    "test_e2e_bcc64_blink_errors": _reads_work(_uses(programs=("blink",), discs=(_BCC,))),
    # it links the programs of test_e2e_placement and some assembly modules, and runs one
    "test_e2e_bcc64_blink_placement": _reads_work(_uses(programs=("blink",), discs=(_BCC,),
                                                        builds=_SHELL_LIBS + ("src/bdos/bank.b",))),
    # it links CHA on the BC64 and compares with the host-built src/bdos/cha.prg and cha.o
    "test_e2e_bcc64_blink_link": _reads_work(_uses(programs=("blink",), discs=(_BCC,), builds=("src/bdos/cha.b",))),
    "test_e2e_bcc64_blink_bdos": _reads_work(_uses(programs=("blink",), discs=(_BCC,), builds=("src/bdos/bdos.b",))),
    "test_e2e_bcc64_blink_basm2": _reads_work(_uses(programs=("blink",), discs=(_BCC,), builds=("src/bcc64/basm2.b",))),
    "test_e2e_bcc64_blink_basm": _reads_work(_uses(programs=("blink",), discs=(_BCC,), builds=("src/bcc64/basm.b",))),
    # bcc64: the compiler passes BCC, BCC2, BCC3 (A = bcc.bdd, B = work.bdd). The sources on B are TextEd files
    # written on the host (ftool_text, global); only a module that types `texted` runs TextEd.
    "test_e2e_bcc64_bcc_errors": _reads_work(_uses(programs=("bcc",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc_chain": _reads_work(_uses(programs=("bcc", "bcc2", "bcc3", "blink"), discs=(_BCC,))),
    "test_e2e_bcc64_pre_hash": _reads_work(_uses(programs=("bcc",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc_smoke": _reads_work(_uses(programs=("bcc",), pins=("src/bdos/helloworld.b",) + _HEADERS)),
    "test_e2e_bcc64_bcc_hello": _bcc_corpus("bcc", "helloworld"),
    "test_e2e_bcc64_bcc_corpus_libs_1": _bcc_corpus("bcc", "std", "stdio", "strings", "stdmem", "bdostls"),
    "test_e2e_bcc64_bcc_corpus_libs_2": _bcc_corpus("bcc", "bdosargs", "bdosh"),
    "test_e2e_bcc64_bcc_corpus_libs_3": _bcc_corpus("bcc", "bdioh", "random"),
    "test_e2e_bcc64_bcc_corpus_programs_1": _bcc_corpus("bcc", "ls", "cp"),
    "test_e2e_bcc64_bcc_corpus_programs_2": _bcc_corpus("bcc", "rm", "cha"),
    "test_e2e_bcc64_bcc_corpus_programs_3": _bcc_corpus("bcc", "cat"),
    "test_e2e_bcc64_bcc_corpus_texted": _bcc_corpus("bcc", "texted"),
    "test_e2e_bcc64_bcc_join": _reads_work(_uses(programs=("bcc",), pins=_HEADERS)),
    "test_e2e_bcc64_placement": _reads_work(_uses(programs=("bcc", "bcc2", "bcc3") + _BASM_PASSES)),
    "test_e2e_bcc64_bcc_parts": _reads_work(_uses(programs=("bcc", "bcc2"), pins=_HEADERS)),
    "test_e2e_bcc64_bcc2_smoke": _reads_work(_uses(programs=("bcc2",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc2_hello": _reads_work(_uses(programs=("bcc", "bcc2"), pins=("src/bdos/helloworld.b",) + _HEADERS)),
    "test_e2e_bcc64_bcc2_probe": _reads_work(_uses(programs=("bcc2",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc2_corpus_libs": _bcc_corpus("bcc2", "std", "stdio", "strings", "stdmem", "bdostls",
                                                   "bdosargs", "bdosh", "bdioh", "random"),
    "test_e2e_bcc64_bcc2_corpus_programs_1": _bcc_corpus("bcc2", "helloworld", "ls", "cp"),
    "test_e2e_bcc64_bcc2_corpus_programs_2": _bcc_corpus("bcc2", "rm", "cha", "cat"),
    "test_e2e_bcc64_bcc2_corpus_texted": _bcc_corpus("bcc2", "texted"),
    "test_e2e_bcc64_bcc2_errors": _reads_work(_uses(programs=("bcc2",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc3_smoke": _reads_work(_uses(programs=("bcc3",), pins=("src/bdos/helloworld.b",) + _HEADERS)),
    "test_e2e_bcc64_bcc3_forms": _reads_work(_uses(programs=("bcc3",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc3_hello": _bcc_corpus("bcc3", "helloworld"),
    "test_e2e_bcc64_bcc3_probe": _reads_work(_uses(programs=("bcc3",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc3_corpus_libs": _bcc_corpus("bcc3", "std", "stdio", "strings", "stdmem", "bdostls",
                                                   "bdosargs", "bdosh", "bdioh", "random"),
    "test_e2e_bcc64_bcc3_corpus_programs_1": _bcc_corpus("bcc3", "helloworld", "ls", "cp"),
    "test_e2e_bcc64_bcc3_corpus_programs_2": _bcc_corpus("bcc3", "rm", "cha", "cat"),
    "test_e2e_bcc64_bcc3_corpus_texted": _bcc_corpus("bcc3", "texted"),
    "test_e2e_bcc64_bcc3_errors": _reads_work(_uses(programs=("bcc3",), pins=_HEADERS)),
    "test_e2e_bcc64_bcc3_link_1": _reads_work(_bcc3_link("helloworld", "ls", via_bcc3=True)),
    "test_e2e_bcc64_bcc3_link_2": _reads_work(_bcc3_link("cp", "rm")),
    "test_e2e_bcc64_bcc3_link_3": _reads_work(_bcc3_link("cha", "cat")),
    "test_e2e_bcc64_bcc3_link_4": _reads_work(_bcc3_link("texted")),
    # the whole session TextEd -> BCC -> BCC2 -> BCC3 -> BLINK, linking with the objects of bcc.bdd
    "test_e2e_bcc64_bcc3_session": _reads_work(_uses(programs=("texted", "bcc", "bcc2", "bcc3", "blink"), discs=(_BCC,),
                                         pins=("src/bdos/helloworld.b",) + _HEADERS)),
}


def area_of_module(module):
    """Area of an e2e module name ('tests.' prefix optional), or None if unmapped."""
    return MODULE_AREA.get(module.rsplit(".", 1)[-1] if module.startswith("tests.") else module)


def discover_modules(tests_dir=HERE):
    """Names of the e2e modules (as run_tests.py recognises them) in tests_dir."""
    names = []
    for path in sorted(glob.glob(os.path.join(tests_dir, "test_*.py"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if name.startswith("test_e2e_") or name == "test_bc64_smoke":
            names.append(name)
    return names


def modules_of_areas(areas, modules):
    """The modules (from the discovered list) that belong to any of the areas, in order."""
    wanted = set(areas)
    return [m for m in modules if area_of_module(m) in wanted]


def areas_with_modules(modules):
    """Sorted areas that own at least one of the modules."""
    return sorted({area_of_module(m) for m in modules} - {None})


def is_slow(module):
    """True if the module (name, 'tests.' prefix optional) is listed in SLOW."""
    return (module[len("tests."):] if module.startswith("tests.") else module) in SLOW


def pinned_modules(paths):
    """Slow modules whose pins or own test file (src/tests/<module>.py) are among the changed paths."""
    paths = set(paths)
    return sorted(m for m in SLOW
                  if "src/tests/%s.py" % m in paths or paths & set(SLOW_PINS.get(m, ())))


def happy_ids(module):
    """Happy-path ids of one module (in HAPPY order)."""
    module = module[len("tests."):] if module.startswith("tests.") else module
    return [i for i in HAPPY if i == module or i.startswith(module + ".")]


def _normalise(path):
    path = path.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def _rule_areas(path):
    """The areas of the first RULES entry matching path, or None when no rule matches."""
    for patterns, areas in RULES:
        if any(fnmatch.fnmatchcase(path, p) for p in patterns):
            return areas
    return None


# ---- source closure (§2.4.5 of #319) -------------------------------------------------------------

_DIRECTIVE = re.compile(r"^[ \t]*#(include|link)[ \t]+[\"<]?([^\s\">]+)", re.M)
_DIRECTIVE_CACHE = {}


def _directives(full):
    """(kind, name) of the #include / #link lines of one source file (cached by size and mtime)."""
    try:
        stat = os.stat(full)
    except OSError:
        return ()
    key = (full, stat.st_mtime_ns, stat.st_size)
    if key not in _DIRECTIVE_CACHE:
        with open(full, encoding="latin-1") as handle:
            _DIRECTIVE_CACHE[key] = tuple(_DIRECTIVE.findall(handle.read()))
    return _DIRECTIVE_CACHE[key]


def _resolve(name, folder, root):
    """Repo path of the file name as seen from folder: the folder itself, then SOURCE_DIRS."""
    for directory in (folder,) + SOURCE_DIRS:
        rel = posixpath.normpath(directory + "/" + name if directory else name)
        if os.path.isfile(os.path.join(root, rel)):
            return rel
    return None


def source_closure(paths, root=REPO_ROOT):
    """Repo paths of the sources that building the given sources reads, transitively (object mode).

    `#include X.h` is textual (the header and what it includes). `#include X.b` with an X.h beside it
    reads X.h and links the object X, so X.b and its own closure are in. `#include X.b` without X.h
    pastes the part X.b. `#link X` links the object X, built from X.b if it exists, else X.basm.
    Names resolve in the including file's folder, then src/bdos, src/bcc64, src/bc.
    """
    seen = set()
    todo = [_normalise(p) for p in paths]
    while todo:
        rel = todo.pop()
        if rel in seen or not os.path.isfile(os.path.join(root, rel)):
            continue
        seen.add(rel)
        folder = rel.rpartition("/")[0]
        for kind, name in _directives(os.path.join(root, rel)):
            if kind == "link":
                found = _resolve(name + ".b", folder, root) or _resolve(name + ".basm", folder, root)
                if found:
                    todo.append(found)
                continue
            found = _resolve(name, folder, root)
            if not found:
                continue
            todo.append(found)
            stem, ext = os.path.splitext(found)
            if ext == ".b" and os.path.isfile(os.path.join(root, stem + ".h")):
                todo.append(stem + ".h")  # reads the header, links the object X (X.b, above)
    return seen


def program_source(stem, root=REPO_ROOT):
    """Repo path of a program's main source (src/bdos/<stem>.b, else src/bcc64/<stem>.b), or None."""
    for directory in PROGRAM_DIRS:
        rel = "%s/%s.b" % (directory, stem)
        if os.path.isfile(os.path.join(root, rel)):
            return rel
    return None


def disc_sources(disc, root=REPO_ROOT):
    """Repo paths of the sources of every file built onto the disc (from its manifest), with the manifest."""
    manifest = DISC_MANIFESTS[disc]
    folder = manifest.rpartition("/")[0]
    sources = [manifest]
    with open(os.path.join(root, manifest), encoding="utf-8") as handle:
        for line in handle:
            fields = line.split()
            if len(fields) < 2 or fields[0].startswith("#") or fields[1] == "-":
                continue
            built = folder + "/" + fields[1]
            directory, _, name = built.rpartition("/")
            stem, ext = os.path.splitext(name)
            if directory == folder + "/build/bdos128":
                sources.extend(BOOT_SOURCES)  # BDOS.SYS, composed by bdos128.py
                continue
            if directory == folder + "/build/asm":
                directory = "src/bcc64"
            if ext in (".prg", ".o", ".sector"):
                # a linked image or an object comes from X.b (a B source) or X.basm; the boot sector from X.basm
                exts = (".basm",) if ext == ".sector" else (".b", ".basm")
                found = [directory + "/" + stem + e for e in exts
                         if os.path.isfile(os.path.join(root, directory, stem + e))]
                sources.extend(found[:1])
            else:
                sources.append(built)
    return source_closure(sources, root) | {manifest}


def boot_closure(root=REPO_ROOT):
    """The sources of BDOS.SYS and its boot loader."""
    return source_closure(BOOT_SOURCES, root)


# ---- test-file imports (§2.4.4 rule 7) -----------------------------------------------------------

def _imported_names(text):
    """Names of the modules one Python source imports (any form: plain, from, parenthesized, nested), by ast."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()  # an unparsable file is caught by its own test run; its launcher names still count
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 1:  # relative, inside the tests package
            if node.module:
                names.add(node.module)  # from .X import Y
            else:
                names.update(alias.name for alias in node.names)  # from . import X, Y
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names.add(node.module)
            if node.module == "tests":  # from tests import X, Y
                names.update(alias.name for alias in node.names)
    return {n[len("tests."):] if n.startswith("tests.") else n for n in names}


def _references(tests_dir, module, keep=()):
    """Names of the src/tests files that one file imports (or names as a launcher script, "X.py").

    Only names of existing files count, and the names in keep even when their file is gone (a deleted helper).
    """
    with open(os.path.join(tests_dir, module + ".py"), encoding="utf-8") as handle:
        text = handle.read()
    names = set(re.findall(r"[\"'](\w+)\.py[\"']", text)) | _imported_names(text)
    return {n for n in names
            if n != module and (n in keep or os.path.isfile(os.path.join(tests_dir, n + ".py")))}


def importers(helper, modules, tests_dir=HERE):
    """The e2e modules (of the list) that import the src/tests file `helper` (a stem), transitively.

    The graph is the head tree's. A deleted helper or launcher still selects the files that name it (their
    reference to the missing file is kept); a file that dropped its reference is itself a changed path, so it
    and its importers are selected by their own change. Imports relative to the tests package count too.
    """
    graph = {}

    def reaches(name, stack=()):
        if name not in graph:
            graph[name] = _references(tests_dir, name, keep=(helper,)) \
                if os.path.isfile(os.path.join(tests_dir, name + ".py")) else set()
        if helper in graph[name]:
            return True
        return any(reaches(n, stack + (name,)) for n in graph[name] if n not in stack and n != name)

    return {m for m in modules if m != helper and reaches(m)}


# ---- module selection (§2.4.4) -------------------------------------------------------------------

def _is_e2e_name(module):
    return module.startswith("test_e2e_") or module == "test_bc64_smoke"


class _Context:
    """Lazily computed closures for one selection call (one root, one module list)."""

    def __init__(self, root):
        self.root = root
        self._closures = {}

    def closure(self, key, paths):
        if key not in self._closures:
            self._closures[key] = source_closure(paths, self.root)
        return self._closures[key]

    def boot(self):
        return self.closure(("boot",), BOOT_SOURCES)

    def program(self, stem):
        source = program_source(stem, self.root)
        return self.closure(("program", stem), [source] if source else [])

    def disc(self, disc):
        key = ("disc", disc)
        if key not in self._closures:
            self._closures[key] = disc_sources(disc, self.root)
        return self._closures[key]


def _declared_selects(uses, path, ctx):
    """True if a module with these declarations exercises the source path."""
    if uses["every"]:
        return True
    if uses["boots"] and path in ctx.boot():
        return True
    if any(path in ctx.program(stem) for stem in uses["programs"]):
        return True
    if any(path in ctx.disc(disc) for disc in uses["discs"]):
        return True
    if uses["builds"] and path in ctx.closure(("builds",) + uses["builds"], uses["builds"]):
        return True
    return any(fnmatch.fnmatchcase(path, pin) for pin in uses["pins"])


def _pins_of(module):
    return SLOW_PINS.get(module, ())


def _select(path, modules, ctx, tests_dir):
    """(selected modules, global?) for one normalised path."""
    areas = _rule_areas(path)
    if areas is not None:
        return (set(modules), True) if areas else (set(), False)
    directory, _, name = path.rpartition("/")
    if directory == "src/tests" and name.endswith(".py"):
        stem = name[:-3]
        if _is_e2e_name(stem) and stem not in MODULE_AREA:
            return set(modules), True  # an unmapped e2e module: conservative
        selected = importers(stem, modules, tests_dir)
        if _is_e2e_name(stem) and stem in modules:
            selected.add(stem)
        return selected, False  # a unit test (or a file no e2e module imports) selects nothing
    if not any(fnmatch.fnmatchcase(path, p) for p in SOURCE_PATHS):
        return set(modules), True  # unknown path: conservative
    selected = set()
    for module in modules:
        uses = MODULE_USES.get(module)
        if uses is None or _declared_selects(uses, path, ctx) or path in _pins_of(module):
            selected.add(module)  # an undeclared module depends on every source (rule 8)
    return selected, False


def modules_for_paths(paths, modules=None, root=REPO_ROOT, tests_dir=HERE):
    """Sorted e2e modules (of the list; default: the discovered ones) that the changed paths select."""
    modules = discover_modules(tests_dir) if modules is None else [_bare(m) for m in modules]
    ctx = _Context(root)
    result = set()
    for path in paths:
        if path.strip():
            result |= _select(_normalise(path), modules, ctx, tests_dir)[0]
    return sorted(result)


def selection_context(root=REPO_ROOT):
    """A reusable context for module_selects (the closures are computed once per context)."""
    return _Context(root)


def module_selects(module, path, ctx=None, tests_dir=HERE):
    """True if a change of the repo path selects the e2e module by its declaration (the --changed rules)."""
    ctx = ctx or _Context(REPO_ROOT)
    return module in _select(_normalise(path), [module], ctx, tests_dir)[0]


def module_covers(module, path, ctx=None, tests_dir=HERE):
    """True if the module's declaration accounts for the repo path: a change of it selects the module, or the
    global rules (rules 1-2: every module, or none) decide it so a declaration is moot."""
    path = _normalise(path)
    return _rule_areas(path) is not None or module_selects(module, path, ctx, tests_dir)


def module_files(module, tests_dir=HERE):
    """The src/tests files (stems) the e2e module imports, transitively, as --changed sees them (not itself)."""
    seen, todo = set(), [module]
    while todo:
        for name in _references(tests_dir, todo.pop()):
            if name not in seen and name != module:
                seen.add(name)
                todo.append(name)
    return seen


def _bare(module):
    return module[len("tests."):] if module.startswith("tests.") else module


def areas_for_path(path, root=REPO_ROOT, tests_dir=HERE):
    """Areas whose e2e tests the change of one repo-relative path triggers.

    A global path, an unknown path and an unmapped e2e module give every area; any other path gives
    the areas of the modules it selects.
    """
    path = _normalise(path)
    modules = discover_modules(tests_dir)
    selected, is_global = _select(path, modules, _Context(root), tests_dir)
    if is_global:
        return set(ALL)
    areas = {area_of_module(m) for m in selected}
    return set(ALL) if None in areas else areas  # a discovered but unmapped module: conservative


def areas_for_paths(paths, root=REPO_ROOT, tests_dir=HERE):
    """Union of areas_for_path over the paths."""
    result = set()
    for path in paths:
        result |= areas_for_path(path, root, tests_dir)
    return result


def _git(args, cwd):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True)


def _is_commit(sha, cwd):
    if not sha or set(sha) == {"0"}:
        return False
    return _git(["rev-parse", "--verify", "--quiet", sha + "^{commit}"], cwd).returncode == 0


def _changed_paths(base, head, cwd):
    """The paths of the diff base..head, or None when the range does not resolve."""
    if not (_is_commit(base, cwd) and _is_commit(head, cwd)):
        return None
    diff = _git(["diff", "--name-only", base, head], cwd)
    if diff.returncode != 0:
        return None
    return [line for line in diff.stdout.splitlines() if line.strip()]


def changed_areas(base, head, cwd=REPO_ROOT, tests_dir=HERE):
    """Sorted areas (with e2e modules) to run for the diff base..head; all if unresolvable."""
    available = areas_with_modules(discover_modules(tests_dir))
    paths = _changed_paths(base, head, cwd)
    if paths is None:
        return available
    triggered = areas_for_paths(paths)
    return [a for a in available if a in triggered]


def changed_modules(base, head, cwd=REPO_ROOT, tests_dir=HERE):
    """Sorted e2e modules the diff base..head selects; every module if unresolvable."""
    paths = _changed_paths(base, head, cwd)
    if paths is None:
        return discover_modules(tests_dir)
    return modules_for_paths(paths, tests_dir=tests_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    changed = sub.add_parser("changed", help="areas to run for a commit range (JSON array)")
    changed.add_argument("--base", default="")
    changed.add_argument("--head", default="HEAD")
    modules = sub.add_parser("modules", help="e2e modules selected by paths or a commit range (JSON array)")
    modules.add_argument("--paths", nargs="+", metavar="PATH", help="repo-relative changed paths")
    modules.add_argument("--base", default="")
    modules.add_argument("--head", default="HEAD")
    sub.add_parser("list", help="area -> modules (JSON object)")
    args = parser.parse_args(argv)
    if args.command == "changed":
        print(json.dumps(changed_areas(args.base, args.head), separators=(",", ":")))
    elif args.command == "modules":
        selected = modules_for_paths(args.paths) if args.paths else changed_modules(args.base, args.head)
        print(json.dumps(selected, separators=(",", ":")))
    else:
        found = discover_modules()
        print(json.dumps({a: modules_of_areas([a], found) for a in AREAS}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
