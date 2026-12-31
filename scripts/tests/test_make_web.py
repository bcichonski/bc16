"""Tests of scripts/make_web.py. They build the site from a fake build-output tree in a temp
folder (no disc build, no browser) and read the real emulator sources of src/ (read-only).
Run from scripts/: python3 -m unittest tests.test_make_web -v
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SCRIPTS, "make_web.py")
sys.path.insert(0, SCRIPTS)
import make_release  # noqa: E402
import make_web  # noqa: E402

ROOT = make_release.find_root(SCRIPTS)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BUILD_DATE = "2026-12-10T12:00:00Z"
MAP_TEXT = "0x0100 label other\n0x0abc label readstr_loop\n0x0def label var_promptbuf\n"
MAP_PATH = "src/bc81asmc/bcOS/bcos.map"
PAGE0_MAP_PATH = "src/build/bdos128/bdos7.map"
PAGE0_MAP_TEXT = "0x0123 label readstr_loop\n"


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as handle:
        handle.write(data)


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_built(built, extra_discs=(), map_text=MAP_TEXT):
    """Stand-in build outputs: every required file with its own bytes, plus extra discs."""
    for path in make_release.BC64_BUILT_FILES:
        write(os.path.join(built, *path.split("/")), b"stand-in " + path.encode())
    for name in extra_discs:
        write(os.path.join(built, "src", name), b"stand-in extra " + name.encode())
    write(os.path.join(built, *MAP_PATH.split("/")), map_text)
    write(os.path.join(built, *PAGE0_MAP_PATH.split("/")), PAGE0_MAP_TEXT)


class MakeWebCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="make_web_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.built = os.path.join(self.tmp, "built")
        self.out = os.path.join(self.tmp, "site")
        self.notes = []

    def build(self, root=ROOT, out=None):
        return make_web.make_web(root, out or self.out, built_root=self.built, commit=COMMIT,
                                 build_date=BUILD_DATE, note=self.notes.append)

    def manifest(self):
        with open(os.path.join(self.out, "manifest.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def fake_source(self, with_web):
        """A temp source root: the real emulator sources, plus a fake src/web/ when asked."""
        root = os.path.join(self.tmp, "source")
        src = os.path.join(ROOT, "src")
        for name in ("bc818x_isa.py", "bc64.py"):
            write(os.path.join(root, "src", name), read(os.path.join(src, name)))
        for name in os.listdir(os.path.join(src, "bc64")):
            if name.endswith(".py"):
                write(os.path.join(root, "src", "bc64", name),
                      read(os.path.join(src, "bc64", name)))
        if with_web:
            write(os.path.join(root, "src", "web", "index.html"), b"<html>")
            write(os.path.join(root, "src", "web", "js", "app.js"), b"// app")
            write(os.path.join(root, "src", "web", "__pycache__", "x.pyc"), b"junk")
            write(os.path.join(root, "src", "web", ".env"), b"SECRET=1")
            write(os.path.join(root, "src", "web", "js", "old.pyo"), b"junk")
        return root


class LayoutTests(MakeWebCase):
    def test_site_holds_rom_discs_zip_manifest_and_page(self):
        write_built(self.built, extra_discs=("srcbdos.bdd",))
        write(os.path.join(self.built, "src", "sub", "hidden.bdd"), b"x")
        write(os.path.join(self.built, "src", "notes.txt"), b"x")
        root = self.fake_source(with_web=True)
        self.build(root=root)
        discs = [n for n in os.listdir(os.path.join(self.built, "src")) if n.endswith(".bdd")]
        for name in discs:
            self.assertEqual(read(os.path.join(self.out, "discs", name)),
                             read(os.path.join(self.built, "src", name)))
        self.assertIn("srcbdos.bdd", os.listdir(os.path.join(self.out, "discs")))
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "discs"))), sorted(discs))
        rom = make_web.rom_path()
        self.assertEqual(read(os.path.join(self.out, "rom", os.path.basename(rom))),
                         read(os.path.join(self.built, *rom.split("/"))))
        for name in ("manifest.json", "bc64py.zip"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)))
        self.assertEqual(read(os.path.join(self.out, "index.html")), b"<html>")
        self.assertEqual(read(os.path.join(self.out, "js", "app.js")), b"// app")
        self.assertFalse(os.path.exists(os.path.join(self.out, "__pycache__")))
        self.assertFalse(os.path.exists(os.path.join(self.out, ".env")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "js", "old.pyo")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "notes.txt")))
        self.assertEqual(self.notes, [])

    def test_absent_page_folder_builds_rest_and_prints_note(self):
        write_built(self.built)
        root = self.fake_source(with_web=False)
        self.build(root=root)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "index.html")))
        self.assertEqual(len(self.notes), 1)
        self.assertIn("src/web", self.notes[0])


class ZipTests(MakeWebCase):
    def test_zip_holds_emulator_sources_and_imports(self):
        write_built(self.built)
        self.build()
        with zipfile.ZipFile(os.path.join(self.out, "bc64py.zip")) as archive:
            names = archive.namelist()
            expected = {"bc818x_isa.py", "bc64.py"}
            for name in os.listdir(os.path.join(ROOT, "src", "bc64")):
                if name.endswith(".py"):
                    expected.add("bc64/" + name)
            self.assertTrue(expected <= set(names))
            for must in ("bc64/bc64_web.py", "bc64/bc64_machine.py"):
                self.assertIn(must, names)
            self.assertEqual(names, sorted(names))
            for name in names:
                parts = name.split("/")
                self.assertNotIn("tests", parts)
                self.assertNotIn("testdata", parts)
                self.assertNotIn("__pycache__", parts)
                self.assertTrue(name.endswith(".py"), name)
            unpacked = os.path.join(self.tmp, "unpacked")
            archive.extractall(unpacked)
        completed = subprocess.run(
            [sys.executable, "-c", "from bc64 import bc64_web; print(bc64_web.WebMachine.__name__)"],
            cwd=unpacked, env={"PYTHONPATH": unpacked, "PATH": os.environ.get("PATH", "")},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            encoding="utf-8")
        self.assertEqual(completed.returncode, 0, completed.stderr)


class ManifestTests(MakeWebCase):
    def test_manifest_lists_every_disc_with_existing_paths(self):
        write_built(self.built, extra_discs=("srcbdos.bdd", "srcbasm.bdd"))
        self.build()
        manifest = self.manifest()
        on_disk = sorted(n for n in os.listdir(os.path.join(self.built, "src"))
                         if n.endswith(".bdd"))
        self.assertEqual(sorted(d["name"] for d in manifest["discs"]), on_disk)
        for disc in manifest["discs"]:
            self.assertTrue(os.path.isfile(os.path.join(self.out, *disc["path"].split("/"))))
        self.assertEqual([d["name"] for d in manifest["discs"]][:2], ["os.bdd", "utils.bdd"])
        extras = [d["name"] for d in manifest["discs"][len(make_web_required_discs()):]]
        self.assertEqual(extras, sorted(extras))

    def test_manifest_addresses_commit_date_and_rom_version(self):
        write_built(self.built)
        self.build()
        manifest = self.manifest()
        sys.path.insert(0, os.path.join(ROOT, "src"))
        from bc64 import bc64_web
        expected = bc64_web.read_map_addresses(os.path.join(self.built, *MAP_PATH.split("/")))
        self.assertEqual((manifest["readstr_loop"], manifest["var_promptbuf"]), expected)
        self.assertEqual(manifest["page0_readstr_loop"], 0x0123)
        self.assertIsInstance(manifest["readstr_loop"], int)
        self.assertEqual(manifest["generator"], "make_web")
        self.assertRegex(manifest["commit"], r"^[0-9a-f]{40}$")
        self.assertRegex(manifest["build_date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertRegex(manifest["rom"]["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(manifest["rom"]["version"], "1.3.0")
        self.assertTrue(os.path.isfile(os.path.join(self.out, *manifest["rom"]["path"].split("/"))))

    def test_default_build_date_and_commit_are_well_formed(self):
        write_built(self.built)
        make_web.make_web(ROOT, self.out, built_root=self.built, note=self.notes.append)
        manifest = self.manifest()
        self.assertRegex(manifest["commit"], r"^[0-9a-f]{40}$")
        self.assertRegex(manifest["build_date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


def make_web_required_discs():
    return [p for p in make_release.BC64_BUILT_FILES if p.endswith(".bdd")]


class MissingInputTests(MakeWebCase):
    def test_each_missing_build_output_is_named_and_nothing_is_written(self):
        required = list(make_release.BC64_BUILT_FILES) + [MAP_PATH, PAGE0_MAP_PATH]
        for missing in required:
            with self.subTest(missing=missing):
                shutil.rmtree(self.built, ignore_errors=True)
                write_built(self.built)
                os.remove(os.path.join(self.built, *missing.split("/")))
                with self.assertRaises(make_web.WebError) as caught:
                    self.build()
                self.assertIn(missing, str(caught.exception))
                self.assertIn(make_release.BUILD_COMMAND, str(caught.exception))
                self.assertFalse(os.path.exists(self.out))
                self.assertEqual(os.listdir(self.tmp).count("site"), 0)

    def test_missing_label_is_named(self):
        write_built(self.built, map_text="0x0100 label readstr_loop\n")
        with self.assertRaises(make_web.WebError) as caught:
            self.build()
        self.assertIn("var_promptbuf", str(caught.exception))
        self.assertIn("bcos.map", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_missing_page0_label_names_page0_map(self):
        write_built(self.built)
        write(os.path.join(self.built, *PAGE0_MAP_PATH.split("/")), "0x0100 label other\n")
        with self.assertRaises(make_web.WebError) as caught:
            self.build()
        self.assertIn("readstr_loop", str(caught.exception))
        self.assertIn("bdos7.map", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_malformed_address_names_the_map(self):
        write_built(self.built, map_text="0xZZZ label readstr_loop\n0x1 label var_promptbuf\n")
        with self.assertRaises(make_web.WebError) as caught:
            self.build()
        self.assertIn("bcos.map", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_missing_emulator_source_is_named(self):
        write_built(self.built)
        root = self.fake_source(with_web=False)
        os.remove(os.path.join(root, "src", "bc64", "bc64_web.py"))
        with self.assertRaises(make_web.WebError) as caught:
            self.build(root=root)
        self.assertIn("bc64_web.py", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_cached_import_of_another_root_does_not_hide_a_missing_dependency(self):
        write_built(self.built)
        self.build()  # imports bc64.bc64_web from the real sources
        root = self.fake_source(with_web=False)
        os.remove(os.path.join(root, "src", "bc64", "bc64_machine.py"))
        shutil.rmtree(self.out)
        with self.assertRaises(make_web.WebError) as caught:
            self.build(root=root)
        self.assertIn("bc64_web", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))


class OutputFolderTests(MakeWebCase):
    def test_rebuild_removes_stale_files(self):
        write_built(self.built)
        self.build()
        write(os.path.join(self.out, "stale.txt"), b"old")
        write(os.path.join(self.out, "discs", "gone.bdd"), b"old")
        self.build()
        self.assertFalse(os.path.exists(os.path.join(self.out, "stale.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "discs", "gone.bdd")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))

    def test_unrelated_folders_are_refused_and_left_intact(self):
        write_built(self.built)
        unrelated = os.path.join(self.tmp, "unrelated")
        write(os.path.join(unrelated, "keep.txt"), b"mine")
        foreign = os.path.join(self.tmp, "foreign")
        write(os.path.join(foreign, "manifest.json"), json.dumps({"name": "other"}))
        write(os.path.join(foreign, "keep.txt"), b"mine")
        for folder in (unrelated, foreign):
            with self.subTest(folder=folder):
                with self.assertRaises(make_web.WebError) as caught:
                    self.build(out=folder)
                self.assertIn(folder, str(caught.exception))
                self.assertEqual(read(os.path.join(folder, "keep.txt")), b"mine")
                self.assertFalse(os.path.exists(os.path.join(folder, "bc64py.zip")))

    def test_empty_existing_folder_is_replaced(self):
        write_built(self.built)
        os.makedirs(self.out)
        self.build()
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))

    def test_marker_decides_ownership(self):
        write_built(self.built)
        keys = {"commit": "x", "readstr_loop": 1, "var_promptbuf": 2}
        for name, manifest in (("three_keys", keys), ("other_generator", dict(keys, generator="x")),
                               ("list", [1])):
            with self.subTest(name=name):
                folder = os.path.join(self.tmp, name)
                write(os.path.join(folder, "manifest.json"), json.dumps(manifest))
                write(os.path.join(folder, "keep.txt"), b"mine")
                with self.assertRaises(make_web.WebError):
                    self.build(out=folder)
                self.assertEqual(read(os.path.join(folder, "keep.txt")), b"mine")
        folder = os.path.join(self.tmp, "marked")
        write(os.path.join(folder, "manifest.json"), json.dumps({"generator": "make_web"}))
        write(os.path.join(folder, "old.txt"), b"old")
        self.build(out=folder)
        self.assertFalse(os.path.exists(os.path.join(folder, "old.txt")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "bc64py.zip")))

    def snapshot(self, folder):
        found = {}
        for top, dirs, files in os.walk(folder):
            for name in dirs:
                found[os.path.relpath(os.path.join(top, name), folder)] = None
            for name in files:
                path = os.path.join(top, name)
                found[os.path.relpath(path, folder)] = read(path)
        return found

    def test_failure_while_staging_keeps_previous_site_and_leaves_no_temp(self):
        write_built(self.built, extra_discs=("srcbdos.bdd",))
        self.build(root=self.fake_source(with_web=True))
        before = self.snapshot(self.out)
        self.assertIn("bc64py.zip", before)
        with mock.patch.object(make_web, "build_zip", side_effect=OSError("disk full")):
            with self.assertRaises(make_web.WebError):
                self.build()
        self.assertEqual(self.snapshot(self.out), before)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith(".make_web")], [])

    def test_folder_replaced_by_unrelated_one_during_staging_is_left_intact(self):
        write_built(self.built)
        self.build()
        real_stage = make_web.stage_site

        def stage_then_replace(*args):
            real_stage(*args)
            shutil.rmtree(self.out)
            write(os.path.join(self.out, "keep.txt"), b"mine")

        with mock.patch.object(make_web, "stage_site", side_effect=stage_then_replace):
            with self.assertRaises(make_web.WebError) as caught:
                self.build()
        self.assertIn(self.out, str(caught.exception))
        self.assertEqual(self.snapshot(self.out), {"keep.txt": b"mine"})
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith(".make_web")], [])

    def test_filesystem_failure_is_a_make_web_error(self):
        write_built(self.built)
        blocker = os.path.join(self.tmp, "blocker")
        write(blocker, b"a file")
        with self.assertRaises(make_web.WebError):
            self.build(out=os.path.join(blocker, "site"))

    def test_default_output_folder_is_ignored_by_git(self):
        completed = subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", "dist/web/manifest.json"],
                                   stdin=subprocess.DEVNULL)
        self.assertEqual(completed.returncode, 0)


class CliTests(MakeWebCase):
    def test_refused_output_folder_gives_one_error_line_and_exit_1(self):
        unrelated = os.path.join(self.tmp, "unrelated")
        write(os.path.join(unrelated, "keep.txt"), b"mine")
        completed = subprocess.run([sys.executable, SCRIPT, "--out", unrelated], cwd=self.tmp,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   stdin=subprocess.DEVNULL, encoding="utf-8")
        self.assertEqual(completed.returncode, 1)
        lines = completed.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("make_web: error:"))
        self.assertIn(unrelated, lines[0])
        self.assertEqual(os.listdir(unrelated), ["keep.txt"])


    def test_cli_filesystem_failure_gives_one_error_line(self):
        blocker = os.path.join(self.tmp, "blocker")
        write(blocker, b"a file")
        completed = subprocess.run([sys.executable, SCRIPT, "--out", os.path.join(blocker, "s")],
                                   cwd=self.tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   stdin=subprocess.DEVNULL, encoding="utf-8")
        self.assertEqual(completed.returncode, 1)
        lines = completed.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, completed.stderr)
        self.assertTrue(lines[0].startswith("make_web: error:"))


class Rework2Tests(MakeWebCase):
    def test_failed_final_rename_never_deletes_the_only_backup(self):
        write_built(self.built)
        self.build()
        real_rename = os.rename
        out = self.out

        def rename(src, dst):
            if dst == out and os.path.basename(src).startswith(".make_web-") \
                    and not os.path.basename(src).startswith(".make_web-old-"):
                write(os.path.join(out, "intruder.txt"), "x")
                raise OSError("simulated")
            return real_rename(src, dst)

        with mock.patch.object(make_web.os, "rename", side_effect=rename):
            with self.assertRaises(make_web.WebError) as caught:
                self.build()
        message = str(caught.exception)
        self.assertIn(".make_web-old-", message)
        kept = re.search(r"kept in (\S+)", message).group(1)
        self.assertTrue(os.path.isfile(os.path.join(kept, "manifest.json")))
        self.assertTrue(os.path.isfile(os.path.join(out, "intruder.txt")))

    def test_failed_final_rename_restores_previous_site_when_destination_is_free(self):
        write_built(self.built)
        self.build()
        real_rename = os.rename

        def rename(src, dst):
            if dst == self.out and not os.path.basename(src).startswith(".make_web-old-"):
                raise OSError("simulated")
            return real_rename(src, dst)

        with mock.patch.object(make_web.os, "rename", side_effect=rename):
            with self.assertRaises(make_web.WebError):
                self.build()
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith(".make_web-")], [])

    def test_git_ignored_files_are_not_published_and_dot_directories_are(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        write_built(self.built)
        root = self.fake_source(with_web=True)
        write(os.path.join(root, "src", "web", ".well-known", "note.txt"), "wk")
        write(os.path.join(root, "src", "web", "local_settings.py"), "secret")
        write(os.path.join(root, ".gitignore"), "local_settings.py\n")
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for args in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", root] + args, check=True, env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        with mock.patch.dict(os.environ, env):
            self.build(root=root)
        self.assertTrue(os.path.isfile(os.path.join(self.out, ".well-known", "note.txt")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "index.html")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "local_settings.py")))

    def test_output_inside_page_sources_is_refused(self):
        write_built(self.built)
        root = self.fake_source(with_web=True)
        out = os.path.join(root, "src", "web", "preview")
        with self.assertRaises(make_web.WebError) as caught:
            self.build(root=root, out=out)
        self.assertIn("src/web", str(caught.exception))
        self.assertFalse(os.path.exists(out))

    def test_read_only_page_folder_still_builds_a_writable_site(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root ignores permission bits")
        write_built(self.built)
        root = self.fake_source(with_web=True)
        web = os.path.join(root, "src", "web")
        os.chmod(os.path.join(web, "index.html"), 0o444)
        os.chmod(os.path.join(web, "js"), 0o555)
        os.chmod(web, 0o555)
        self.addCleanup(lambda: (os.chmod(web, 0o755), os.chmod(os.path.join(web, "js"), 0o755)))
        self.build(root=root)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "bc64py.zip")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "js", "app.js")))
        self.build(root=root)

    def test_syntax_error_in_emulator_source_is_one_error_naming_the_file(self):
        write_built(self.built)
        root = self.fake_source(with_web=False)
        write(os.path.join(root, "src", "bc64", "bc64_web.py"), "def (:\n")
        with self.assertRaises(make_web.WebError) as caught:
            self.build(root=root)
        self.assertIn("bc64_web.py", str(caught.exception))


class NoThirdPartyTests(MakeWebCase):
    def test_site_is_built_with_no_site_packages_importable(self):
        write_built(self.built)
        root = self.fake_source(with_web=True)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import make_web; "
                "assert not any('site-packages' in p or 'dist-packages' in p for p in sys.path); "
                "make_web.make_web(sys.argv[2], sys.argv[3], built_root=sys.argv[4], "
                "commit='0' * 40, build_date='2026-12-10T12:00:00Z')")
        completed = subprocess.run(
            [sys.executable, "-I", "-S", "-c", code, SCRIPTS, root, self.out, self.built],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            encoding="utf-8")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "manifest.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "bc64py.zip")))


class RealOutputTests(MakeWebCase):
    def test_real_build_outputs_give_the_addresses_of_the_real_map(self):
        needed = list(make_release.BC64_BUILT_FILES) + [MAP_PATH, PAGE0_MAP_PATH]
        absent = [p for p in needed if not os.path.isfile(os.path.join(ROOT, *p.split("/")))]
        if absent:
            self.skipTest("no build outputs (%s missing); run %s in src/"
                          % (absent[0], make_release.BUILD_COMMAND))
        make_web.make_web(ROOT, self.out, commit=COMMIT, build_date=BUILD_DATE,
                          note=self.notes.append)
        sys.path.insert(0, os.path.join(ROOT, "src"))
        from bc64 import bc64_web
        expected = bc64_web.read_map_addresses(os.path.join(ROOT, *MAP_PATH.split("/")))
        manifest = self.manifest()
        self.assertEqual((manifest["readstr_loop"], manifest["var_promptbuf"]), expected)
        self.assertEqual(manifest["page0_readstr_loop"],
                         bc64_web.read_page0_address(os.path.join(ROOT, *PAGE0_MAP_PATH.split("/"))))


class DiscGroupTests(MakeWebCase):
    def test_disc_groups_follow_the_rule(self):
        write_built(self.built, extra_discs=("srcbdos.bdd", "notes.bdd"))
        self.build()
        groups = {disc["name"]: disc["group"] for disc in self.manifest()["discs"]}
        self.assertEqual(groups["os.bdd"], "system")
        self.assertEqual(groups["bcc.bdd"], "system")
        self.assertEqual(groups["work.bdd"], "work")
        self.assertEqual(groups["srcbdos.bdd"], "source")
        self.assertEqual(groups["notes.bdd"], "work")
        self.assertTrue(set(groups.values()) <= {"system", "source", "work"})

    def test_rule_for_stand_in_names(self):
        self.assertEqual(make_web.disc_group("work.bdd"), "work")
        self.assertEqual(make_web.disc_group("os.bdd"), "system")
        self.assertEqual(make_web.disc_group("srcnew.bdd"), "source")
        self.assertEqual(make_web.disc_group("userdisc.bdd"), "work")
        self.assertEqual(make_web.disc_group("sourcelike.bdd"), "work")


class ExtraDiscTests(MakeWebCase):
    def test_site_publishes_a_source_disc_after_the_required_discs(self):
        write_built(self.built, extra_discs=("srcbdos.bdd",))
        self.build()
        names = [d["name"] for d in self.manifest()["discs"]]
        self.assertIn("srcbdos.bdd", names)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "discs", "srcbdos.bdd")))
        self.assertEqual(names[:len(make_web_required_discs())], make_web_required_discs_names())


def make_web_required_discs_names():
    return [os.path.basename(p) for p in make_web_required_discs()]


if __name__ == "__main__":
    unittest.main()
