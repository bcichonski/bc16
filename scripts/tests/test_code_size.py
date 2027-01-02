"""Tests of scripts/code_size.py. The programs of the unit tests live in temp trees with a temp
CSV; only the repo check reads the real sources and src/bc/code_size.csv (read-only).
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import contextlib
import glob
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import code_size  # noqa: E402

ROOT = code_size.ROOT


def program(value):
    return "byte main()\n{\n    return %d;\n}\n" % value


class TempTree(unittest.TestCase):
    """A temp source root (src/bdos, src/bc/code) and a temp CSV path."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test_code_size_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "root")
        os.makedirs(os.path.join(self.root, "src", "bdos"))
        os.makedirs(os.path.join(self.root, "src", "bc", "code"))
        self.csv = os.path.join(self.tmp, "code_size.csv")

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        with open(path, "w", encoding="utf8", newline="") as handle:
            handle.write(text)

    def run_main(self, *args, env=None):
        """Run code_size.main in-process; return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        saved = dict(os.environ)
        try:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
            os.environ.update(env or {})
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = code_size.main(["--root", self.root, "--csv", self.csv] + list(args))
        finally:
            os.environ.clear()
            os.environ.update(saved)
        return code, out.getvalue(), err.getvalue()

    def csv_lines(self):
        with open(self.csv, "r", encoding="utf8", newline="") as handle:
            return handle.read().splitlines()


class AssemblerLoading(unittest.TestCase):
    def test_measuring_works_with_src_on_the_python_path(self):
        # an editable install puts src/ on sys.path, where the package bc81asmc
        # would shadow the module bc81asmc.py
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.join(ROOT, "src")
        code = ("import code_size; asm, grammar = code_size.load_assembler(); "
                "assert hasattr(asm, 'compile'); "
                "print(code_size.assemble('.org 0x6000\\nkil\\n'))")
        result = subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class RepoCheck(unittest.TestCase):
    def test_repo_discovers_the_known_programs(self):
        found = code_size.discover(ROOT)
        for prefix in ("bdos/", "code/"):
            self.assertTrue([key for key in found if key.startswith(prefix)], prefix)
        for key, path in found.items():
            self.assertTrue(os.path.isfile(path), key)
            self.assertTrue(path.endswith(".b"), key)
            with open(path, "r", encoding="utf8") as handle:
                self.assertRegex(handle.read(), code_size.MAIN_RE, key)
        # every bdos disc program that any src/*.bddmanifest links from src/bdos is discovered
        for manifest in sorted(glob.glob(os.path.join(ROOT, "src", "*.bddmanifest"))):
            with open(manifest, "r", encoding="utf8") as handle:
                for line in handle:
                    columns = line.split("#", 1)[0].split()
                    if len(columns) >= 2 and columns[1].startswith("bdos/") and columns[1].endswith(".prg"):
                        self.assertIn(columns[1][:-4], found, "%s: %s" % (os.path.basename(manifest), columns[1]))
        self.assertNotIn("bdos/std", found)
        self.assertNotIn("code/stdio", found)


class Discovery(TempTree):
    def test_skips_files_without_main_and_sorts_ids(self):
        self.write("src/bdos/zed.b", program(1))
        self.write("src/bdos/lib.b", "byte helper()\n{\n    return 1;\n}\n")
        self.write("src/bdos/notes.txt", "byte main()")
        self.write("src/bc/code/alpha.b", program(2))
        self.assertEqual(list(code_size.discover(self.root)), ["bdos/zed", "code/alpha"])


class Measuring(TempTree):
    def test_tiny_program_size_equals_the_btap_codelen(self):
        self.write("src/bdos/tiny.b", program(7))
        results, failures = code_size.measure_all(self.root)
        self.assertEqual(failures, {})
        found = results["bdos/tiny"]
        # build the same program with the real tools in a temp folder and read the .btap header
        work = os.path.join(self.tmp, "work")
        os.makedirs(work)
        shutil.copyfile(os.path.join(self.root, "src", "bdos", "tiny.b"), os.path.join(work, "tiny.b"))
        subprocess.run([sys.executable, os.path.join(ROOT, "src", "bc", "bc.py"),
                        os.path.join(work, "tiny.b")], check=True, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, os.path.join(ROOT, "src", "bc81asmc", "bc81asmc.py"),
                        "--btap", os.path.join(work, "tiny.basm")], check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        with open(os.path.join(work, "tiny.btap"), "rb") as handle:
            bits = handle.read()
        header = bytes(sum(bits[i * 8 + b] << b for b in range(8)) for i in range(11))
        codelen = header[8] * 256 + header[9]
        self.assertEqual(found.size, codelen)
        self.assertEqual(found.start, header[6] * 256 + header[7])
        self.assertEqual(len(found.sha), 12)

    def test_measuring_does_not_write_into_the_source_tree(self):
        self.write("src/bdos/tiny.b", program(1))
        code_size.measure_all(self.root)
        self.assertEqual(os.listdir(os.path.join(self.root, "src", "bdos")), ["tiny.b"])


class Modes(TempTree):
    def seed(self):
        self.write("src/bdos/one.b", program(1))
        self.write("src/bc/code/two.b", program(2))
        self.assertEqual(self.run_main("--record")[0], 0)

    def test_record_creates_header_and_one_row_per_program(self):
        self.seed()
        lines = self.csv_lines()
        self.assertEqual(lines[0], "date,program,start,bytes,basm_sha")
        self.assertEqual([line.split(",")[1] for line in lines[1:]], ["bdos/one", "code/two"])
        self.assertTrue(lines[1].split(",")[2].startswith("0x"))

    def test_record_is_idempotent_and_check_passes(self):
        self.seed()
        before = self.csv_lines()
        code, _, _ = self.run_main("--record")
        self.assertEqual(code, 0)
        self.assertEqual(self.csv_lines(), before)
        self.assertEqual(self.run_main("--check")[0], 0)

    def test_check_reports_a_size_change(self):
        self.seed()
        self.write("src/bdos/one.b", "byte main()\n{\n    byte a;\n    a <- 1;\n    return a;\n}\n")
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("bdos/one", err)
        self.assertIn("->", err)
        self.assertNotIn("code/two", err)
        self.assertIn(code_size.RECORD_COMMAND, err)

    def test_check_reports_a_same_size_code_change(self):
        self.seed()
        self.write("src/bdos/one.b", program(3))
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("bdos/one: code changed, same size", err)

    def test_report_exits_zero_when_sizes_differ_and_shows_the_delta(self):
        self.seed()
        self.write("src/bdos/one.b", "byte main()\n{\n    byte a;\n    a <- 1;\n    return a;\n}\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("| bdos/one |", out)
        self.assertIn("**total**", out)
        row = [line for line in out.splitlines() if line.startswith("| bdos/one |")][0]
        self.assertRegex(row.split("|")[-2].strip(), r"^\+\d+$")

    def test_check_and_record_handle_new_program(self):
        self.seed()
        self.write("src/bdos/three.b", program(3))
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("bdos/three: new program", err)
        self.run_main("--record")
        self.assertEqual(len(self.csv_lines()), 4)
        self.assertEqual(self.run_main("--check")[0], 0)

    def test_removed_program_is_reported_and_recorded_as_gone(self):
        self.seed()
        os.remove(os.path.join(self.root, "src", "bdos", "one.b"))
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("bdos/one: removed", err)
        self.run_main("--record")
        last = self.csv_lines()[-1].split(",")
        self.assertEqual(last[1], "bdos/one")
        self.assertEqual(last[3], "")
        self.assertEqual(self.run_main("--check")[0], 0)
        before = self.csv_lines()
        self.run_main("--record")
        self.assertEqual(self.csv_lines(), before)

    def test_record_appends_only_changed_rows(self):
        self.seed()
        self.write("src/bdos/one.b", program(3))
        self.run_main("--record")
        lines = self.csv_lines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[-1].split(",")[1], "bdos/one")

    def test_latest_row_wins_over_earlier_rows(self):
        self.write("src/bdos/one.b", program(1))
        results, _ = code_size.measure_all(self.root)
        found = results["bdos/one"]
        good = "2026-01-02,bdos/one,0x%04x,%d,%s" % (found.start, found.size, found.sha)
        stale = "2026-01-01,bdos/one,0x6000,1,abcdefabcdef"
        for rows in (stale + "\n" + good, good):
            with open(self.csv, "w", encoding="utf8", newline="") as handle:
                handle.write("date,program,start,bytes,basm_sha\n" + rows + "\n")
            self.assertEqual(self.run_main("--check")[0], 0)
        with open(self.csv, "w", encoding="utf8", newline="") as handle:
            handle.write("date,program,start,bytes,basm_sha\n" + good + "\n" + stale + "\n")
        self.assertEqual(self.run_main("--check")[0], 1)

    def test_step_summary_is_appended_when_set(self):
        self.seed()
        summary = os.path.join(self.tmp, "summary.md")
        with open(summary, "w", encoding="utf8") as handle:
            handle.write("existing\n")
        code, _, _ = self.run_main(env={"GITHUB_STEP_SUMMARY": summary})
        self.assertEqual(code, 0)
        with open(summary, "r", encoding="utf8") as handle:
            text = handle.read()
        self.assertTrue(text.startswith("existing\n"))
        self.assertIn("| bdos/one |", text)

    def test_a_program_that_fails_to_compile_fails_with_its_name_on_stderr(self):
        self.write("src/bdos/good.b", program(1))
        self.write("src/bdos/broken.b", "byte main()\n{\n    return ;;; (\n")
        for flag in ([], ["--check"], ["--record"]):
            code, _, err = self.run_main(*flag)
            self.assertNotEqual(code, 0, flag)
            self.assertIn("bdos/broken", err)
        self.assertFalse(os.path.exists(self.csv))


class Modules(TempTree):
    """The shared B modules in src/bcc64 (module/<name> rows): discovery, the probe difference, skipping."""

    HEADER = "#define TINY_K 3\nbyte tiny_add(word a, word b)\nbyte tiny_one(byte a)\nbyte tiny_none()\n"
    BODY = ("#include tiny.h\n"
            "byte tiny_add(word a, word b)\n{\n    return a + b + TINY_K;\n}\n"
            "byte tiny_one(byte a)\n{\n    return a + 7;\n}\n"
            "byte tiny_none()\n{\n    return 42;\n}\n")

    def setUp(self):
        super().setUp()
        patcher = unittest.mock.patch.object(code_size, "MODULES", (("tiny", ("std.b",), 0xe100),
                                                                     ("absent", ("std.b",), 0xe100)))
        patcher.start()
        self.addCleanup(patcher.stop)
        os.makedirs(os.path.join(self.root, "src", "bcc64"))

    def add_module(self):
        for name in ("std.b", "std.h"):
            shutil.copyfile(os.path.join(ROOT, "src", "bdos", name), os.path.join(self.root, "src", "bdos", name))
        self.write("src/bcc64/tiny.h", self.HEADER)
        self.write("src/bcc64/tiny.b", self.BODY)

    def test_discovery_lists_only_modules_with_both_files(self):
        self.assertEqual(code_size.discover_modules(self.root), {})
        self.add_module()
        self.assertEqual(list(code_size.discover_modules(self.root)), ["module/tiny"])
        os.remove(os.path.join(self.root, "src", "bcc64", "tiny.h"))
        self.assertEqual(code_size.discover_modules(self.root), {})

    def test_prototypes_and_probe_calls_use_zero_arguments(self):
        self.assertEqual(code_size.prototypes(self.HEADER),
                         [("tiny_add", 2), ("tiny_one", 1), ("tiny_none", 0)])
        with_calls = code_size.probe_source("tiny", ("std.b",), 0xe100, self.HEADER, True)
        without = code_size.probe_source("tiny", ("std.b",), 0xe100, self.HEADER, False)
        self.assertIn("tiny_add(0, 0);", with_calls)
        self.assertIn("tiny_one(0);", with_calls)
        self.assertIn("tiny_none();", with_calls)
        self.assertNotIn("tiny_", without.replace("#include tiny.b", ""))
        self.assertTrue(with_calls.startswith("#code 0x4000\n#heap 0xe100\n"))

    def test_size_is_the_probe_difference_and_nothing_is_written_to_the_root(self):
        self.add_module()
        before = {d: sorted(os.listdir(os.path.join(self.root, "src", d))) for d in ("bdos", "bcc64")}
        results, failures = code_size.measure_all(self.root)
        self.assertEqual(failures, {})
        self.assertEqual(list(results), ["module/tiny"])
        found = results["module/tiny"]
        self.assertEqual(found.start, 0x4000)
        self.assertGreater(found.size, 0)
        self.assertEqual({d: sorted(os.listdir(os.path.join(self.root, "src", d))) for d in ("bdos", "bcc64")}, before)
        # a module with fewer functions is smaller: only its own code counts
        self.write("src/bcc64/tiny.h", "byte tiny_none()\n")
        self.write("src/bcc64/tiny.b", "#include tiny.h\nbyte tiny_none()\n{\n    return 42;\n}\n")
        smaller, _ = code_size.measure_all(self.root)
        self.assertLess(smaller["module/tiny"].size, found.size)
        self.assertNotEqual(smaller["module/tiny"].sha, found.sha)

    def test_dependency_functions_are_called_in_both_probes(self):
        dependency = "byte dep_f(word a)\nbyte dep_g()\n"
        with_calls = code_size.probe_source("tiny", ("std.b", "dep.b"), 0xe100, self.HEADER, True, (dependency,))
        without = code_size.probe_source("tiny", ("std.b", "dep.b"), 0xe100, self.HEADER, False, (dependency,))
        for text in (with_calls, without):
            self.assertIn("dep_f(0);", text)
            self.assertIn("dep_g();", text)
        self.assertIn("tiny_add(0, 0);", with_calls)
        self.assertNotIn("tiny_add(", without)

    def test_module_size_excludes_the_code_of_its_dependency(self):
        self.add_module()
        self.write("src/bcc64/user.h", "byte user_f(byte a)\n")
        self.write("src/bcc64/user.b",
                   "#include dep.b\n#include user.h\nbyte user_f(byte a)\n{\n    return dep_f(a) + 1;\n}\n")
        mods = (("dep", ("std.b",), 0xe100), ("user", ("std.b", "dep.b"), 0xe100))
        sizes = []
        for extra in ("", "byte dep_g(byte a)\n{\n    return a * 3 + 5;\n}\n"):
            self.write("src/bcc64/dep.h", "byte dep_f(byte a)\n" + ("byte dep_g(byte a)\n" if extra else ""))
            self.write("src/bcc64/dep.b", "#include dep.h\nbyte dep_f(byte a)\n{\n    return a + 9;\n}\n" + extra)
            with unittest.mock.patch.object(code_size, "MODULES", mods):
                results, failures = code_size.measure_all(self.root)
            self.assertEqual(failures, {})
            sizes.append((results["module/dep"].size, results["module/user"].size))
        self.assertGreater(sizes[1][0], sizes[0][0])
        self.assertGreater(sizes[0][1], 0)
        self.assertEqual(sizes[0][1], sizes[1][1])

    def test_record_and_check_treat_module_rows_like_programs(self):
        self.add_module()
        self.assertEqual(self.run_main("--record")[0], 0)
        lines = self.csv_lines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1].split(",")[1:3], ["module/tiny", "0x4000"])
        self.assertEqual(self.run_main("--check")[0], 0)
        self.write("src/bcc64/tiny.b", self.BODY.replace("a + 7", "a + 8"))
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("module/tiny", err)
        os.remove(os.path.join(self.root, "src", "bcc64", "tiny.b"))
        code, _, err = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("module/tiny: removed", err)

    def test_a_root_without_the_modules_skips_them_silently(self):
        self.write("src/bdos/good.b", program(1))
        results, failures = code_size.measure_all(self.root)
        self.assertEqual(list(results), ["bdos/good"])
        self.assertEqual(failures, {})
        self.assertEqual(self.run_main("--record")[0], 0)
        self.assertEqual(len(self.csv_lines()), 2)


MANIFEST = "# comment\nBDOS.SYS  bdos/bdos.prg  SR  role=system\nLS.PRG  bdos/ls.prg  SRX  # tail\nTEST.B  bdos/testb.sectors  RW\n"


def fake_link(images):
    """A build_linked seam: writes the images {rel: (bytes, org)} and their maps in tmp/src."""
    def build(root, tmp):
        src = os.path.join(tmp, "src")
        for rel, (image, org) in images.items():
            path = os.path.join(src, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(image)
            with open(path[:-4] + ".map", "w", encoding="utf8") as handle:
                handle.write("; bc81asmc map x.prg (linked by blink)\n; org 0x%04x end 0x6100\n" % org)
        return src, None
    return build


class LinkedImages(TempTree):
    def test_no_manifests_no_prg_ids(self):
        self.assertEqual({}, code_size.discover_prg(self.root))

    def test_prg_ids_come_from_the_manifests(self):
        self.write("src/disc.bddmanifest", MANIFEST)
        self.write("src/utils.bddmanifest", "HELLO.PRG  bdos/helloworld.prg  RX\nLS.PRG  bdos/ls.prg  RX\n")
        self.write("src/basm.bddmanifest", "BASM.PRG  build/asm/basm.prg  RX\n")
        self.assertEqual({"prg/basm": "build/asm/basm.prg", "prg/bdos": "bdos/bdos.prg",
                          "prg/helloworld": "bdos/helloworld.prg", "prg/ls": "bdos/ls.prg"},
                         code_size.discover_prg(self.root))

    def test_measure_image_is_length_org_and_image_hash(self):
        build = fake_link({"bdos/x.prg": (b"\x01\x02\x03", 0x6000)})
        src, _ = build(self.root, self.tmp)
        found = code_size.measure_image(os.path.join(src, "bdos", "x.prg"))
        self.assertEqual((0x6000, 3), (found.start, found.size))
        self.assertEqual(hashlib.sha256(b"\x01\x02\x03").hexdigest()[:12], found.sha)

    def test_record_then_check_a_prg_row(self):
        self.write("src/utils.bddmanifest", "LS.PRG  bdos/ls.prg  RX\n")
        with unittest.mock.patch.object(code_size, "build_linked", fake_link({"bdos/ls.prg": (b"abcd", 0x6000)})):
            self.assertEqual(0, self.run_main("--record")[0])
            self.assertEqual(2, len(self.csv_lines()))
            self.assertIn(",prg/ls,0x6000,4,", self.csv_lines()[1])
            self.assertEqual(0, self.run_main("--check")[0])
            code, out, _ = self.run_main()
            self.assertIn("prg/ls", out)
        with unittest.mock.patch.object(code_size, "build_linked", fake_link({"bdos/ls.prg": (b"abce", 0x6000)})):
            code, _, err = self.run_main("--check")
            self.assertEqual(1, code)
            self.assertIn("prg/ls: code changed", err)

    def test_failed_link_build_fails_the_prg_ids(self):
        self.write("src/utils.bddmanifest", "LS.PRG  bdos/ls.prg  RX\n")
        with unittest.mock.patch.object(code_size, "build_linked", lambda root, tmp: (tmp, "link build failed: x")):
            code, _, err = self.run_main()
        self.assertEqual(1, code)
        self.assertIn("prg/ls: link build failed", err)

    def test_composed_image_takes_the_installer_start_and_the_whole_image_hash(self):
        installer = b"\x19\x00\x15\x74"
        image = installer + b"\x55" * 20
        folder = self.make_composed(image, installer, 0x0f00)
        found = code_size.measure_image(os.path.join(folder, "bdos128.prg"))
        self.assertEqual((0x0f00, len(image)), (found.start, found.size))
        self.assertEqual(hashlib.sha256(image).hexdigest()[:12], found.sha)

    def test_composed_image_is_refused_when_it_does_not_begin_with_the_installer_bytes(self):
        folder = self.make_composed(b"\x01\x02\x03\x04", b"\x19\x00", 0x0f00)
        with self.assertRaisesRegex(ValueError, "bdos128.prg does not begin with the bytes of bdosinst.bin"):
            code_size.measure_image(os.path.join(folder, "bdos128.prg"))

    def test_composed_image_without_its_part_map_is_refused(self):
        installer = b"\x19\x00"
        folder = self.make_composed(installer + b"\x01", installer, 0x0f00)
        os.remove(os.path.join(folder, "bdosinst.map"))
        self.assertTrue(os.path.isfile(os.path.join(folder, "bdosinst.bin")))
        with self.assertRaisesRegex(ValueError, "bdos128.prg has no map"):
            code_size.measure_image(os.path.join(folder, "bdos128.prg"))

    def test_composed_image_without_its_part_binary_is_refused(self):
        installer = b"\x19\x00"
        folder = self.make_composed(installer + b"\x01", installer, 0x0f00)
        os.remove(os.path.join(folder, "bdosinst.bin"))
        self.assertTrue(os.path.isfile(os.path.join(folder, "bdosinst.map")))
        with self.assertRaisesRegex(ValueError, "bdos128.prg has no map"):
            code_size.measure_image(os.path.join(folder, "bdos128.prg"))

    def test_composed_image_is_a_prg_row_from_its_installer_part(self):
        installer = b"\x19\x00\x15"
        image = installer + b"\x77" * 10
        self.write("src/disc.bddmanifest", "BDOS.SYS  build/bdos128/bdos128.prg  SR  role=system\n")
        with unittest.mock.patch.object(code_size, "build_linked", fake_composed(image, installer, 0x0f00)):
            self.assertEqual(0, self.run_main("--record")[0])
        self.assertEqual(2, len(self.csv_lines()))
        self.assertIn(",prg/bdos128,0x0f00,%d,%s" % (len(image), hashlib.sha256(image).hexdigest()[:12]),
                      self.csv_lines()[1])

    def test_other_image_without_a_map_still_fails_and_record_writes_nothing(self):
        self.write("src/utils.bddmanifest", "LS.PRG  bdos/ls.prg  RX\n")

        def build(root, tmp):
            path = os.path.join(tmp, "src", "bdos", "ls.prg")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(b"abcd")
            return os.path.join(tmp, "src"), None

        with unittest.mock.patch.object(code_size, "build_linked", build):
            code, _, err = self.run_main("--record")
        self.assertEqual(1, code)
        self.assertIn("prg/ls: linked image not measured", err)
        self.assertFalse(os.path.exists(self.csv))

    def make_composed(self, image, part, org):
        """A temp build folder with bdos128.prg (image) and, when given, the installer's bin and map."""
        folder = tempfile.mkdtemp(prefix="composed_", dir=self.tmp)
        with open(os.path.join(folder, "bdos128.prg"), "wb") as handle:
            handle.write(image)
        if part is not None:
            with open(os.path.join(folder, "bdosinst.bin"), "wb") as handle:
                handle.write(part)
            with open(os.path.join(folder, "bdosinst.map"), "w", encoding="utf8") as handle:
                handle.write("; bc81asmc map bdosinst.bin (linked by blink)\n; org 0x%04x end 0x0fea\n" % org)
        return folder


def fake_composed(image, part, org):
    """A build_linked seam: writes build/bdos128/bdos128.prg in tmp/src, with the installer's bin and map."""
    def build(root, tmp):
        src = os.path.join(tmp, "src")
        folder = os.path.join(src, "build", "bdos128")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "bdos128.prg"), "wb") as handle:
            handle.write(image)
        with open(os.path.join(folder, "bdosinst.bin"), "wb") as handle:
            handle.write(part)
        with open(os.path.join(folder, "bdosinst.map"), "w", encoding="utf8") as handle:
            handle.write("; bc81asmc map bdosinst.bin (linked by blink)\n; org 0x%04x end 0x0fea\n" % org)
        return src, None
    return build


if __name__ == "__main__":
    unittest.main()
