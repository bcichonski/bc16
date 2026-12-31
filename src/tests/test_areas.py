"""Tests of src/tests/e2e_areas.py, the e2e area map (silent; static checks only)."""
import ast
import fnmatch
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(HERE, "e2e_areas.py")

_spec = importlib.util.spec_from_file_location("e2e_areas_under_test", SCRIPT)
areas = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(areas)


def _module_tests(module):
    """{class name: {test names}} of a module, read from its source (never imported)."""
    with open(os.path.join(HERE, module + ".py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return {
        node.name: {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
        for node in tree.body if isinstance(node, ast.ClassDef)
    }


class MapTests(unittest.TestCase):
    def test_every_discovered_e2e_module_is_mapped_to_a_known_area(self):
        for module in areas.discover_modules(HERE):
            self.assertIn(module, areas.MODULE_AREA, module + " is missing from MODULE_AREA")
            self.assertIn(areas.area_of_module(module), areas.AREAS)

    def test_map_names_no_missing_module(self):
        self.assertEqual(sorted(areas.MODULE_AREA), sorted(areas.discover_modules(HERE)))

    def test_area_of_module_accepts_tests_prefix_and_unknown(self):
        self.assertEqual(areas.area_of_module("tests.test_e2e_calc"), "bdos")
        self.assertEqual(areas.area_of_module("test_e2e_rom"), "bcos")
        self.assertIsNone(areas.area_of_module("test_e2e_nonexistent"))

    def test_modules_of_areas_filters_the_given_list(self):
        found = ["test_e2e_calc", "test_e2e_rom", "test_e2e_return", "test_e2e_harness"]
        self.assertEqual(areas.modules_of_areas(["bcos", "compiler"], found),
                         ["test_e2e_rom", "test_e2e_return"])
        self.assertEqual(areas.modules_of_areas(["assembler"], found), [])

    def test_every_happy_id_resolves_statically(self):
        for ident in areas.HAPPY:
            parts = ident.split(".")
            self.assertIn(parts[0], areas.MODULE_AREA, ident)
            if len(parts) == 1:
                continue
            tests = _module_tests(parts[0])
            self.assertIn(parts[1], tests, ident)
            if len(parts) == 3:
                self.assertIn(parts[2], tests[parts[1]], ident)
                self.assertTrue(parts[2].startswith("test_"), ident)

    def test_every_area_with_modules_has_a_happy_id(self):
        modules = areas.discover_modules(HERE)
        for area in areas.areas_with_modules(modules):
            ids = [i for m in areas.modules_of_areas([area], modules) for i in areas.happy_ids(m)]
            self.assertTrue(ids, "area %s has no happy test" % area)

    def test_happy_ids_of_a_module(self):
        for module in sorted(areas.MODULE_AREA):
            with self.subTest(module=module):
                ids = areas.happy_ids(module)
                self.assertEqual(ids, areas.happy_ids("tests." + module))
                for ident in ids:
                    self.assertTrue(ident == module or ident.startswith(module + "."), ident)
                self.assertEqual(ids, [i for i in areas.HAPPY if i in ids])  # in HAPPY order
        for ident in areas.HAPPY:  # completeness: every HAPPY id is returned for its own module
            self.assertIn(ident, areas.happy_ids(ident.split(".")[0]), ident)
        self.assertEqual(areas.happy_ids("test_e2e_no_such_module"), [])

    def test_areas_with_modules_leaves_out_an_area_without_module(self):
        modules = ["test_e2e_rom"]
        self.assertEqual(areas.areas_with_modules(modules), [areas.area_of_module("test_e2e_rom")])
        self.assertEqual(areas.areas_with_modules([]), [])


def _booting_modules():
    """The discovered e2e modules declared as booting bdos."""
    return {m for m in areas.discover_modules(HERE) if areas.MODULE_USES[m]["boots"]}


def _booting_areas():
    return {areas.area_of_module(m) for m in _booting_modules()}


class TriggerTests(unittest.TestCase):
    def check(self, paths, expected):
        self.assertEqual(areas.areas_for_paths(paths), set(expected), paths)

    def test_docs_and_scripts_trigger_nothing(self):
        self.check(["docs/x.md"], [])
        self.check(["README.md", "src/bdos/notes.md", "LICENSE", "scripts/verify.sh",
                    "bc/grammar.txt", ".github/workflows/release.yml",
                    "src/bc/code_size.csv"], [])

    def test_web_page_changes_trigger_nothing(self):
        self.check(["src/web/index.html", "src/web/app.js"], [])
        self.check(["src/web/sub/nested/worker.js"], [])

    def test_pages_workflow_triggers_nothing_and_tests_workflow_triggers_all(self):
        self.check([".github/workflows/pages.yml"], [])
        self.check([".github/workflows/tests.yml"], areas.AREAS)

    def test_unit_test_only_changes_trigger_nothing(self):
        self.check(["src/tests/test_ftool.py", "src/tests/test_areas.py"], [])
        self.check(["src/bc64/tests/test_cpu.py", "src/bc/tests/test_x.py",
                    "src/bc81asmc/tests/test_y.py"], [])

    def test_e2e_module_triggers_its_area_only(self):
        self.check(["src/tests/test_e2e_calc.py"], ["bdos"])
        self.check(["src/tests/test_bc64_smoke.py"], ["bdos"])
        self.check(["src/tests/test_e2e_rom.py"], ["bcos"])
        self.check(["src/tests/test_e2e_return.py", "src/tests/test_e2e_harness.py"],
                   ["compiler", "emulator"])

    def test_unmapped_e2e_module_triggers_everything(self):
        self.check(["src/tests/test_e2e_brand_new.py"], areas.AREAS)

    def test_shared_paths_trigger_everything(self):
        for path in ["src/bc/bc.py", "src/bc81asmc/bcOS/bcos.basm",
                     "src/bc/code/x.b", "src/bc64.py", "src/bc64/cpu.py",
                     "src/bc64/testdata/e2e/x.txt", "run_tests.py", "pyproject.toml",
                     ".github/workflows/tests.yml", "src/tests/e2e_harness.py",
                     "src/tests/e2e_areas.py", "src/tests/__init__.py", "src/buildos",
                     "src/makedisc", "src/ftool", "src/ftool_text.py"]:
            self.check([path], areas.AREAS)
        # #319: a bdos library source in BDOS.SYS gives the areas of the booting modules, not every area
        for path in ["src/bdos/strings.b", "src/bdos/std.b"]:
            self.assertEqual(areas.areas_for_path(path), _booting_areas(), path)

    def test_bdos_only_paths_trigger_bdos_and_compiler(self):
        # #319: the modules that run or inspect them, not two whole areas
        for path, runs in (("src/bdos/ls.b", "test_e2e_ls_free"), ("src/bdos/texted.b", "test_e2e_texted"),
                           ("src/disc.bddmanifest", "test_e2e_disc")):
            selected = areas.modules_for_paths([path])
            self.assertIn(runs, selected, path)
            self.assertNotIn("test_e2e_bcos", selected, path)
            self.assertNotIn("test_e2e_basm_obj", selected, path)
            self.assertIn("bdos", areas.areas_for_path(path), path)
            self.assertNotIn("assembler", areas.areas_for_path(path), path)

    def test_unknown_path_triggers_everything(self):
        self.check(["something/unknown.bin"], areas.AREAS)

    def test_union_over_paths_and_normalisation(self):
        self.check(["docs/a.md", "./src/tests/test_e2e_calc.py"], ["bdos"])
        self.check(["src/tests/test_e2e_calc.py", "src/tests/test_e2e_rom.py"], ["bdos", "bcos"])
        self.check([], [])

    def test_object_build_tooling_triggers_everything_by_an_explicit_rule(self):
        # #126: every disc program is linked by blink.py through bcl, so they are shared build tooling
        for path in ["src/bcl", "src/blink.py", "src/bof.py"]:
            self.check([path], areas.AREAS)
            ruled = [a for patterns, a in areas.RULES
                     if any(fnmatch.fnmatchcase(path, p) for p in patterns)]
            self.assertTrue(ruled, path)
            self.assertEqual(set(ruled[0]), set(areas.AREAS), path)
        # #319: bdio is in the boot closure (BDOS.SYS): every booting module, no explicit rule
        booting = _booting_modules()
        for path in ["src/bdos/bdio.h", "src/bdos/bdio.b"]:
            self.assertEqual(set(areas.modules_for_paths([path])), booting, path)
            self.assertFalse([a for patterns, a in areas.RULES
                              if any(fnmatch.fnmatchcase(path, p) for p in patterns)], path)


class CliTests(unittest.TestCase):
    def run_cli(self, *args, cwd=REPO):
        proc = subprocess.run([sys.executable, SCRIPT] + list(args), cwd=cwd,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def all_areas(self):
        return areas.areas_with_modules(areas.discover_modules(HERE))

    def test_zero_empty_or_bad_base_gives_all_areas_with_modules(self):
        for base in ("0" * 40, "", "deadbeef" * 5, "not-a-commit"):
            out = self.run_cli("changed", "--base", base, "--head", "HEAD")
            self.assertEqual(json.loads(out), self.all_areas(), base)
            self.assertEqual(out.strip(), json.dumps(self.all_areas(), separators=(",", ":")))

    def test_bad_base_outside_a_repository_gives_all_areas(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.run_cli("changed", "--base", "abc", "--head", "HEAD", cwd=tmp)
        self.assertEqual(json.loads(out), self.all_areas())

    def test_real_commit_range_gives_a_sorted_subset(self):
        probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD~1^{commit}"],
                               cwd=REPO, capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest("clone has no parent commit")
        result = json.loads(self.run_cli("changed", "--base", "HEAD~1", "--head", "HEAD"))
        self.assertIsInstance(result, list)
        self.assertEqual(result, sorted(result))
        self.assertTrue(set(result) <= set(self.all_areas()))

    def test_same_commit_gives_no_areas(self):
        probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
                               cwd=REPO, capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest("not a git clone")
        self.assertEqual(json.loads(self.run_cli("changed", "--base", "HEAD", "--head", "HEAD")), [])


class SlowTests(unittest.TestCase):
    def test_every_slow_entry_is_a_mapped_module_listed_once(self):
        self.assertEqual(len(areas.SLOW), len(set(areas.SLOW)))
        self.assertTrue(set(areas.SLOW) <= set(areas.MODULE_AREA))

    def test_basm_errors_is_not_slow(self):
        self.assertFalse(areas.is_slow("test_e2e_basm_errors"))

    def test_every_pin_key_is_slow_and_every_pinned_path_exists(self):
        # #319: data pins exist for non-slow modules too (MODULE_USES); SLOW_PINS keys are mapped modules
        self.assertTrue(set(areas.SLOW_PINS) <= set(areas.MODULE_AREA))
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for paths in areas.SLOW_PINS.values():
            for path in paths:
                self.assertTrue(os.path.isfile(os.path.join(root, path)), path)

    def test_pinned_modules_from_source_and_own_test_file(self):
        self.assertEqual(areas.pinned_modules(["src/bc/runtime.basm"]), ["test_e2e_basm_obj_runtime"])
        self.assertEqual(areas.pinned_modules(["src/tests/test_e2e_basm_obj.py"]), ["test_e2e_basm_obj"])
        self.assertEqual(areas.pinned_modules(["src/tests/test_e2e_shared_modules.py"]),
                         ["test_e2e_shared_modules"])
        self.assertEqual(areas.pinned_modules(["src/bcc64/basm.b", "README.md"]), [])

    def test_is_slow_accepts_tests_prefix(self):
        self.assertTrue(areas.is_slow("tests.test_e2e_basm_lib_6"))
        self.assertTrue(areas.is_slow("test_e2e_basm_lib_6"))
        self.assertFalse(areas.is_slow("test_e2e_bcos"))
        self.assertFalse(areas.is_slow("test_e2e_unmapped_new"))

class DeclarationTests(unittest.TestCase):
    """#319 rule 8: every e2e module declares what it exercises, and each declaration names real things."""

    def test_every_discovered_e2e_module_is_declared(self):
        for module in areas.discover_modules(HERE):
            self.assertIn(module, areas.MODULE_USES, module + " is missing from MODULE_USES")

    def test_declarations_name_no_missing_module(self):
        self.assertTrue(set(areas.MODULE_USES) <= set(areas.discover_modules(HERE)))

    def test_every_declared_program_disc_build_and_pin_exists(self):
        for module, uses in sorted(areas.MODULE_USES.items()):
            with self.subTest(module=module):
                self.assertEqual(set(uses), {"programs", "discs", "pins", "builds", "boots", "every"})
                for stem in uses["programs"]:
                    self.assertIsNotNone(areas.program_source(stem), stem)
                for disc in uses["discs"]:
                    self.assertIn(disc, areas.DISC_MANIFESTS)
                for path in uses["builds"]:
                    self.assertTrue(os.path.isfile(os.path.join(REPO, path)), path)
                for pin in uses["pins"]:
                    self.assertTrue(glob.glob(os.path.join(REPO, pin)), pin)

    def test_every_disc_manifest_exists(self):
        for disc, manifest in areas.DISC_MANIFESTS.items():
            self.assertTrue(os.path.isfile(os.path.join(REPO, manifest)), disc)


class SourceClosureTests(unittest.TestCase):
    """#319 §2.4.5: the object-mode closure of a source, on the real sources."""

    def setUp(self):
        self.bdos_sys = areas.source_closure(["src/bdos/bdos.b"])

    def test_include_of_a_header_is_textual(self):
        # bdos.b includes bdosh.h only: the header is read, the library bdosh is not linked
        self.assertIn("src/bdos/bdosh.h", self.bdos_sys)
        self.assertNotIn("src/bdos/bdosh.b", self.bdos_sys)

    def test_include_of_a_library_reads_its_header_and_links_it(self):
        for path in ("src/bdos/std.b", "src/bdos/std.h", "src/bdos/strings.b", "src/bdos/strings.h"):
            self.assertIn(path, self.bdos_sys)

    def test_include_of_a_part_pastes_it(self):
        for part in ("src/bdos/bdiocat.b", "src/bdos/bdiofile.b", "src/bdos/bdiorw.b"):
            self.assertIn(part, self.bdos_sys)
            self.assertFalse(os.path.exists(os.path.join(REPO, part[:-2] + ".h")), part)

    def test_link_follows_b_libraries_and_assembly_modules(self):
        self.assertIn("src/bdos/bdosa.basm", self.bdos_sys)  # bdos.b: #link bdosa
        self.assertIn("src/bdos/stda.basm", self.bdos_sys)  # std.b: #link stda
        self.assertIn("src/bdos/stdio.b", self.bdos_sys)  # bdioh.b: #include stdio.b, transitively

    def test_libraries_only_programs_link_are_left_out(self):
        for library in ("random", "stdmem", "bdostls", "bdosargs"):
            self.assertNotIn("src/bdos/%s.b" % library, self.bdos_sys)
        theodore = areas.source_closure([areas.program_source("theodore")])
        self.assertIn("src/bdos/random.b", theodore)
        self.assertIn("src/bdos/stdmem.b", theodore)

    def test_a_new_include_is_followed_from_the_sources(self):
        with tempfile.TemporaryDirectory() as root:
            bdos = os.path.join(root, "src", "bdos")
            os.makedirs(bdos)
            files = {"prog.b": "#include lib.b\n#include text.h\n", "lib.h": "", "lib.b": "#include lib.h\n#link liba\n",
                     "liba.basm": "", "text.h": "#include more.h\n", "more.h": "", "unused.b": ""}
            for name, text in files.items():
                with open(os.path.join(bdos, name), "w") as handle:
                    handle.write(text)
            found = areas.source_closure(["src/bdos/prog.b"], root=root)
        self.assertEqual(found, {"src/bdos/" + n for n in files if n != "unused.b"})


class ModuleSelectionTests(unittest.TestCase):
    """#319 §2.4.4: a path selects the e2e modules that exercise it (membership and exclusion only)."""

    def selected(self, *paths):
        return set(areas.modules_for_paths(list(paths)))

    def check(self, path, included, excluded):
        selected = self.selected(path)
        for module in included:
            self.assertIn(module, selected, path)
        for module in excluded:
            self.assertNotIn(module, selected, path)

    def test_sample_bdos_library_outside_bdos_sys(self):
        self.check("src/bdos/random.b",
                   ["test_e2e_theodore", "test_e2e_random", "test_e2e_bdos_fatal", "test_e2e_bcc64_bcc_corpus_libs_3",
                    "test_e2e_bcc64_bcc2_corpus_libs", "test_e2e_bcc64_bcc3_corpus_libs",
                    "test_e2e_bcc_disc", "test_e2e_bcc_work", "test_e2e_utils_disc"],
                   ["test_e2e_bcos", "test_e2e_basm_lib_1", "test_e2e_bdos",
                    "test_e2e_bcc64_bcc_corpus_libs_1", "test_e2e_basm_cli"])

    def test_sample_tool_source(self):
        self.check("src/bcc64/blink.b",
                   ["test_e2e_bcc64_blink", "test_e2e_bcc64_blink_link", "test_e2e_bcc64_blink_errors",
                    "test_e2e_bcc_disc", "test_e2e_bcc_work"],
                   ["test_e2e_bcc64_bcc_corpus_libs_1", "test_e2e_bcc64_bcc_corpus_programs_1",
                    "test_e2e_basm_cli", "test_e2e_basm_lib_1", "test_e2e_bdos", "test_e2e_texted"])
        self.assertEqual(areas.areas_for_path("src/bcc64/blink.b") & {"emulator", "assembler", "bcos"}, set())

    def test_sample_helper_selects_its_importers_only(self):
        selected = self.selected("src/tests/e2e_basm_lib.py")
        for module in ("test_e2e_basm_lib_1", "test_e2e_basm_lib_6", "test_e2e_basm_disc_headers"):
            self.assertIn(module, selected)
        for module in selected:
            self.assertTrue(module.startswith("test_e2e_basm_lib_") or module == "test_e2e_basm_disc_headers",
                            module)
        self.assertEqual(areas.areas_for_path("src/tests/e2e_basm_lib.py"), {"bcc64"})

    def test_boot_closure_selects_booting_modules_only(self):
        for path in ("src/bdos/std.b", "src/bdos/boot.basm", "src/bdos/bdiocat.b"):
            selected = self.selected(path)
            self.assertIn("test_e2e_bdos", selected, path)
            self.assertIn("test_e2e_bcc64_bcc3_link_1", selected, path)
            self.assertNotIn("test_e2e_bcos", selected, path)  # a --no-floppy monitor module
            self.assertNotIn("test_e2e_rom", selected, path)
            self.assertFalse(areas.MODULE_USES["test_e2e_bcos"]["boots"])

    def test_every_part_of_the_system_file_selects_all_booting_modules(self):
        # BDOS.SYS is the installer, the common code and page 0 beside the kernel (bdos128.py)
        for part in ("bdosinst", "bdoscom", "bdos7"):
            path = "src/bdos/bc128/%s.basm" % part
            self.assertTrue(os.path.isfile(os.path.join(REPO, path)), path)
            selected = self.selected(path)
            self.assertLessEqual(_booting_modules(), selected, path)
            self.assertNotIn("test_e2e_bcos", selected, path)

    def test_global_path_selects_every_module(self):
        every = set(areas.discover_modules(HERE))
        for path in ("src/bc/bc.py", "src/tests/e2e_harness.py", "run_tests.py", "src/somewhere/new.bin"):
            self.assertEqual(self.selected(path), every, path)

    def test_none_paths_select_nothing(self):
        self.assertEqual(self.selected("docs/05-bdos.md", "src/tests/test_ftool.py", "src/web/app.js"), set())

    def test_undeclared_module_is_selected_by_any_source(self):
        modules = ["test_e2e_bcos", "test_e2e_brand_new_undeclared"]
        for path in ("src/bdos/fddtest.b", "src/bcc64/blink.b", "src/work.bddmanifest"):
            self.assertEqual(areas.modules_for_paths([path], modules=modules), ["test_e2e_brand_new_undeclared"],
                             path)
        self.assertEqual(areas.modules_for_paths(["docs/x.md"], modules=modules), [])

    def test_module_selects_itself_and_its_importers(self):
        selected = self.selected("src/tests/test_e2e_basm_obj.py")
        self.assertIn("test_e2e_basm_obj", selected)
        self.assertIn("test_e2e_basm_obj_fixkinds", selected)  # from test_e2e_basm_obj import ...
        self.assertIn("test_e2e_basm_lib_1", selected)  # through e2e_basm_lib
        self.assertNotIn("test_e2e_bcos", selected)

    def test_helper_selects_its_transitive_importers(self):
        with tempfile.TemporaryDirectory() as tests_dir:
            files = {"helper_a.py": "X = 1\n", "helper_b.py": "import helper_a\n",
                     "launch.py": "", "test_e2e_one.py": "from helper_b import X\n",
                     "test_e2e_two.py": "import os\nPATH = 'launch.py'\n", "test_e2e_three.py": "import os\n"}
            for name, text in files.items():
                with open(os.path.join(tests_dir, name), "w") as handle:
                    handle.write(text)
            modules = areas.discover_modules(tests_dir)
            self.assertEqual(areas.importers("helper_a", modules, tests_dir), {"test_e2e_one"})
            self.assertEqual(areas.importers("helper_b", modules, tests_dir), {"test_e2e_one"})
            self.assertEqual(areas.importers("launch", modules, tests_dir), {"test_e2e_two"})

    def test_every_import_form_reaches_the_helper(self):
        with tempfile.TemporaryDirectory() as tests_dir:
            files = {"helper_a.py": "", "helper_b.py": "", "helper_c.py": "", "helper_d.py": "",
                     "test_e2e_paren.py": "from helper_a import (X,\n                      Y)\n",
                     "test_e2e_list.py": "import os, helper_b as b\n",
                     "test_e2e_package.py": "from tests import (\n    helper_c,\n)\n",
                     "test_e2e_nested.py": "def f():\n    import helper_d\n",
                     "test_e2e_none.py": "import os\n"}
            for name, text in files.items():
                with open(os.path.join(tests_dir, name), "w") as handle:
                    handle.write(text)
            modules = areas.discover_modules(tests_dir)
            self.assertEqual(areas.importers("helper_a", modules, tests_dir), {"test_e2e_paren"})
            self.assertEqual(areas.importers("helper_b", modules, tests_dir), {"test_e2e_list"})
            self.assertEqual(areas.importers("helper_c", modules, tests_dir), {"test_e2e_package"})
            self.assertEqual(areas.importers("helper_d", modules, tests_dir), {"test_e2e_nested"})
        self.assertIn("test_e2e_compile_cycles", self.selected("src/tests/test_e2e_alloc_gap.py"))

    def test_every_e2e_module_is_selected_by_each_tests_file_it_imports(self):
        for module in areas.discover_modules(HERE):
            with open(os.path.join(HERE, module + ".py"), encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names.add(node.module)
            for name in names:
                name = name[len("tests."):] if name.startswith("tests.") else name
                path = "src/tests/%s.py" % name
                if name != module and os.path.isfile(os.path.join(REPO, path)) and areas._rule_areas(path) is None:
                    self.assertIn(module, areas.modules_for_paths([path], modules=[module]), path)

    def test_deleted_helper_or_launcher_still_selects_its_importers(self):
        with tempfile.TemporaryDirectory() as tests_dir:
            files = {"helper_b.py": "import helper_gone\n", "test_e2e_one.py": "from helper_b import X\n",
                     "test_e2e_two.py": "import os\nPATH = 'launch_gone.py'\n",
                     "test_e2e_three.py": "import helper_gone\n", "test_e2e_four.py": "import os\n"}
            for name, text in files.items():
                with open(os.path.join(tests_dir, name), "w") as handle:
                    handle.write(text)
            modules = areas.discover_modules(tests_dir)
            self.assertEqual(areas.importers("helper_gone", modules, tests_dir), {"test_e2e_one", "test_e2e_three"})
            self.assertEqual(areas.importers("launch_gone", modules, tests_dir), {"test_e2e_two"})
            self.assertEqual(areas.modules_for_paths(["src/tests/launch_gone.py"], tests_dir=tests_dir),
                             ["test_e2e_two"])
            self.assertNotIn("helper_gone", areas.module_files("test_e2e_one", tests_dir))  # the scan opens no missing file

    def test_deleted_launcher_of_a_real_module_selects_it(self):
        with tempfile.TemporaryDirectory() as tests_dir:
            for name in ("test_e2e_write_error.py", "test_e2e_alloc_gap.py"):
                shutil.copy(os.path.join(HERE, name), tests_dir)
            modules = areas.discover_modules(tests_dir)
            self.assertIn("test_e2e_write_error", areas.importers("e2e_fail_write_launcher", modules, tests_dir))

    def test_relative_imports_reach_the_helper(self):
        with tempfile.TemporaryDirectory() as tests_dir:
            files = {"helper_a.py": "", "helper_b.py": "", "helper_c.py": "",
                     "test_e2e_from_dot.py": "from . import helper_a\n",
                     "test_e2e_from_dot_module.py": "from .helper_b import X\n",
                     "test_e2e_parent.py": "from .. import helper_c\n"}
            for name, text in files.items():
                with open(os.path.join(tests_dir, name), "w") as handle:
                    handle.write(text)
            modules = areas.discover_modules(tests_dir)
            self.assertEqual(areas.importers("helper_a", modules, tests_dir), {"test_e2e_from_dot"})
            self.assertEqual(areas.importers("helper_b", modules, tests_dir), {"test_e2e_from_dot_module"})
            self.assertEqual(areas.importers("helper_c", modules, tests_dir), set())  # outside the tests package

    def test_bdos_fatal_service_program_is_selected_by_random(self):
        self.assertIn("test_e2e_bdos_fatal", self.selected("src/bdos/random.b"))
        self.assertIn("test_e2e_bdos_fatal", self.selected("src/bdos/random.h"))

    def test_bcc_modules_with_host_written_texted_files_ignore_texted(self):
        # they write TextEd-format sources on the host and run only the compiler pass
        selected = self.selected("src/bdos/texted.b")
        for module in ("test_e2e_bcc64_bcc_smoke", "test_e2e_bcc64_bcc_errors", "test_e2e_bcc64_bcc_join",
                       "test_e2e_bcc64_bcc2_errors"):
            self.assertNotIn(module, selected)
        self.assertIn("test_e2e_bcc64_bcc3_session", selected)  # it types texted

    def test_web_hot_swap_is_selected_by_the_discs_it_lists(self):
        for path in ("src/utils.bddmanifest", "src/work.bddmanifest", "src/bcc.bddmanifest"):
            self.assertIn("test_e2e_web", self.selected(path), path)

    def test_basm_workflow_links_on_the_host_not_with_blink(self):
        self.assertNotIn("test_e2e_basm_workflow", self.selected("src/bcc64/blink.b"))
        self.assertIn("test_e2e_basm_workflow", self.selected("src/bcc64/basm2.b"))
        self.assertIn("test_e2e_basm_workflow", self.selected("src/blink.py"))

    def test_disc_inspectors_are_selected_by_the_disc_contents_and_manifest(self):
        for path in ("src/bcc.bddmanifest", "src/bdos/random.h", "src/bcc64/bcc3.b"):
            self.assertIn("test_e2e_bcc_disc", self.selected(path), path)
        self.assertIn("src/bdos/random.h", areas.disc_sources("basm.bdd"))
        self.assertIn("src/bcc64/basm2.b", areas.disc_sources("basm.bdd"))
        self.assertNotIn("src/bcc64/basm.b", areas.disc_sources("bcc.bdd"))

    def test_data_pin_selects_its_module(self):
        self.assertIn("test_e2e_basm_lib_4", self.selected("src/bdos/fddtesta.basm"))
        self.assertIn("test_e2e_bcc64_bcc_corpus_programs_2", self.selected("src/bdos/cha.b"))
        self.assertIn("test_bc64_smoke", self.selected("src/bdos/testb.sectors"))

    def test_areas_are_those_of_the_selected_modules(self):
        for path in ("src/bdos/random.b", "src/bcc64/blink.b", "src/tests/e2e_basm_lib.py"):
            self.assertEqual(areas.areas_for_path(path),
                             {areas.area_of_module(m) for m in areas.modules_for_paths([path])}, path)


class ModulesCliTests(unittest.TestCase):
    def run_cli(self, *args):
        proc = subprocess.run([sys.executable, SCRIPT, "modules"] + list(args), cwd=REPO,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_paths_print_the_selected_modules_as_json(self):
        out = self.run_cli("--paths", "src/tests/e2e_basm_lib.py", "docs/x.md")
        self.assertEqual(json.loads(out), areas.modules_for_paths(["src/tests/e2e_basm_lib.py"]))
        self.assertEqual(out.strip(), json.dumps(json.loads(out), separators=(",", ":")))

    def test_bad_base_gives_every_module(self):
        self.assertEqual(json.loads(self.run_cli("--base", "0" * 40, "--head", "HEAD")),
                         areas.discover_modules(HERE))

    def test_same_commit_gives_no_module(self):
        probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
                               cwd=REPO, capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest("not a git clone")
        self.assertEqual(json.loads(self.run_cli("--base", "HEAD", "--head", "HEAD")), [])


if __name__ == "__main__":
    unittest.main()
