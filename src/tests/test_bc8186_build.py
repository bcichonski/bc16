"""Tests of the bc8186 BDIOA variant and the experiment build library (#215 T5; unit, silent, clean checkout).

Nothing here needs a built tree: the objects are assembled from sources into temp folders, the discs' staging
rules are checked on the real manifests' text and on fixture files. The library's run against the built tree is
the e2e module's and the measurement's.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bof
import ftool_mkdisc
import bc8186_build_lib as lib

SECTION_TAGS = (bof.TAG_SECTSTAT, bof.TAG_SECTABS)
CHANGED_SECTIONS = ("F_bdio_run", "F_bdio_install")
PROGRAM = "#code 0x6000\n#heap 0xf000\n#include std.b\nbyte main()\n{\n    word a;\n    a <- 10;\n    return 0;\n}\n"


def sections(path):
    """(records before the first section, {section name: [records]}) of an object file."""
    with open(path, "rb") as handle:
        records = bof.read_records(handle.read())
    head, found, current = [], {}, None
    for record in records:
        if record.tag in SECTION_TAGS:
            current = found.setdefault(record.fields["name"], [])
        (head if current is None else current).append(record)
    return [(r.tag, r.content) for r in head], {name: [(r.tag, r.content) for r in recs]
                                                for name, recs in found.items()}


def globals_and_externs(path):
    with open(path, "rb") as handle:
        records = bof.read_records(handle.read())
    return ({r.fields["name"] for r in records if r.tag == bof.TAG_GLOBL},
            {r.fields["name"] for r in records if r.tag == bof.TAG_EXTRN})


def code_bytes(records):
    return b"".join(content for tag, content in records if tag == bof.TAG_CODE)


def install_prefix(records):
    """The records of F_bdio_install before the first local label (bdio_call), fix targets dropped."""
    prefix = []
    for tag, content in records:
        if tag == bof.TAG_LABEL:
            break
        if tag in bof.FIX_SPAN and tag not in bof.FIX_OFFSET_ONLY:
            content = bytes(b for i, b in enumerate(content) if i % 3 == 0)   # the offsets, not the targets
        prefix.append((tag, content))
    return prefix


def tree_state():
    """(path, size, mtime) of every file under src/ except caches: nothing may change while a test runs."""
    state = []
    for folder, dirs, files in os.walk(lib.SRC):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            path = os.path.join(folder, name)
            info = os.stat(path)
            state.append((path, info.st_size, info.st_mtime_ns))
    return sorted(state)


class BdioaVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="bdioa8186-")
        cls.paths = {}
        for name, source, cpu in (("ref", os.path.join(lib.BDOS_DIR, "bdioa.basm"), lib.CPU_8183),
                                  ("var", lib.BDIOA_VARIANT, lib.CPU_8186)):
            folder = os.path.join(cls.tmp, name)
            os.makedirs(folder)
            shutil.copyfile(source, os.path.join(folder, "bdioa.basm"))
            for header in os.listdir(lib.BDOS_DIR):
                if header.endswith(".h"):
                    shutil.copyfile(os.path.join(lib.BDOS_DIR, header), os.path.join(folder, header))
            cls.paths[name] = lib.assemble(folder, "bdioa", cpu)
        cls.ref = sections(cls.paths["ref"])
        cls.var = sections(cls.paths["var"])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_same_module_globals_and_externs(self):
        self.assertEqual(globals_and_externs(self.paths["ref"]), globals_and_externs(self.paths["var"]))
        self.assertEqual(self.ref[0], self.var[0])   # the header record (module BDIOA) and what precedes a section
        self.assertEqual(list(self.ref[1]), list(self.var[1]))

    def test_every_section_but_run_and_install_has_the_same_records(self):
        for name, records in self.ref[1].items():
            if name not in CHANGED_SECTIONS:
                with self.subTest(section=name):
                    self.assertEqual(records, self.var[1][name])

    def test_run_and_install_differ(self):
        for name in CHANGED_SECTIONS:
            with self.subTest(section=name):
                self.assertNotEqual(self.ref[1][name], self.var[1][name])

    def test_the_install_code_before_bdio_call_is_unchanged(self):
        before = install_prefix(self.ref[1]["F_bdio_install"])
        after = install_prefix(self.var[1]["F_bdio_install"])
        self.assertTrue(code_bytes(before))
        self.assertEqual(before, after)

    def test_the_variant_needs_the_bc8186(self):
        result = subprocess.run([sys.executable, lib.ASMC, "--obj", "--cpu", lib.CPU_8183,
                                 os.path.join(self.tmp, "var", "bdioa.basm")],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("bc8186", result.stderr + result.stdout)

    def test_the_variant_keeps_the_80_character_rule(self):
        with open(lib.BDIOA_VARIANT, "r", encoding="ascii") as handle:
            lines = handle.read().split("\n")
        self.assertEqual([], [n for n, line in enumerate(lines, 1) if len(line) > 80])
        self.assertEqual([], [n for n, line in enumerate(lines[:-1], 1) if not line.strip()])


class SmallBuildTests(unittest.TestCase):
    def test_both_cpus_build_a_small_program_from_sources(self):
        before = tree_state()
        with tempfile.TemporaryDirectory(prefix="bc8186-build-") as tmp:
            needs = {}
            for cpu in lib.CPUS:
                work, objects, texts = lib.build_objects(tmp, cpu, libraries=("std",), asm_modules=("stda",))
                self.assertEqual(os.path.join(tmp, cpu), work)
                self.assertLessEqual({"runtime", "std", "stda"}, set(objects))
                self.assertTrue(os.path.isfile(texts["std"]))
                prg = lib.build_program(tmp, cpu, "small", PROGRAM)
                self.assertTrue(os.path.getsize(prg) > 0)
                self.assertEqual(os.path.join(work, "small.prg"), prg)
                with open(os.path.join(work, "small.o"), "rb") as handle:
                    needs[cpu] = {r.fields["name"] for r in bof.read_records(handle.read()) if r.tag == bof.TAG_NEED}
            self.assertEqual({"RT8186"}, needs[lib.CPU_8186] - needs[lib.CPU_8183])
            self.assertNotIn("RT8186", needs[lib.CPU_8183])
            self.assertTrue(os.path.isfile(os.path.join(tmp, lib.CPU_8186, "rt8186.o")))
            self.assertFalse(os.path.exists(os.path.join(tmp, lib.CPU_8183, "rt8186.o")))
            # the bc8186 program uses frame instructions: its object text differs from the bc8183 one
            with open(os.path.join(tmp, lib.CPU_8186, "small.obj.basm")) as handle:
                self.assertIn("xsxi", handle.read())
        self.assertEqual(before, tree_state())

    def test_unknown_cpu_and_missing_source_are_errors(self):
        with tempfile.TemporaryDirectory(prefix="bc8186-build-") as tmp:
            with self.assertRaises(lib.BuildError):
                lib.cpu_dir(tmp, "bc9999")
            os.makedirs(os.path.join(tmp, lib.CPU_8186))
            with self.assertRaises(lib.BuildError):
                lib.build_program(tmp, lib.CPU_8186, "absent")


class ExperimentPathsTests(unittest.TestCase):
    def test_experiment_returns_the_program_object_and_text_paths(self):
        with tempfile.TemporaryDirectory(prefix="bc8186-build-") as tmp:
            result = lib.build_experiment(tmp, discs=False)
            names = (lib.BDOS_MAIN,) + tuple(lib.BCC_TOOLS)
            self.assertEqual(set(names), set(result.program_objects))
            self.assertEqual(set(names), set(result.program_texts))
            for name in names:
                self.assertEqual(os.path.join(tmp, lib.CPU_8186, name + ".o"), result.program_objects[name])
                self.assertTrue(os.path.getsize(result.program_objects[name]) > 0)
                self.assertEqual(os.path.join(tmp, lib.CPU_8186, name + ".obj.basm"), result.program_texts[name])
                self.assertTrue(os.path.isfile(result.program_texts[name]))


class DiscStagingTests(unittest.TestCase):
    def manifest_text(self, name):
        with open(os.path.join(lib.SRC, name), "r", encoding="utf-8") as handle:
            return handle.read()

    def swaps(self, names, folder):
        return {name: os.path.join(folder, name.lower()) for name in names}

    def test_only_the_swapped_files_come_from_the_experiment(self):
        for manifest, names in ((lib.MANIFEST_OS, lib.SWAP_OS), (lib.MANIFEST_BCC, lib.SWAP_BCC)):
            with self.subTest(manifest=manifest):
                swaps = self.swaps(names, "/exp")
                text, swapped = lib.stage_manifest(self.manifest_text(manifest), lib.SRC, swaps)
                self.assertEqual(sorted(names), sorted(swapped))
                original = {n: s for n, s in lib.staged_sources(self.manifest_text(manifest))}
                for name, source in lib.staged_sources(text):
                    if name in swaps:
                        self.assertEqual(os.path.abspath(swaps[name]), source)
                    else:
                        self.assertEqual(os.path.normpath(os.path.join(lib.SRC, original[name])), source)

    def test_the_staged_manifest_parses_with_the_same_files_in_the_same_order(self):
        with tempfile.TemporaryDirectory(prefix="bc8186-disc-") as tmp:
            for manifest, names in ((lib.MANIFEST_OS, lib.SWAP_OS), (lib.MANIFEST_BCC, lib.SWAP_BCC)):
                text, _ = lib.stage_manifest(self.manifest_text(manifest), lib.SRC, self.swaps(names, tmp))
                path = os.path.join(tmp, manifest)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                plain = ftool_mkdisc.parse_manifest(os.path.join(lib.SRC, manifest))
                staged = ftool_mkdisc.parse_manifest(path)
                def keys(lines):
                    return [(l.name, l.ext, l.attribs, l.role, l.start, l.max_sectors, l.kind) for l in lines]

                self.assertEqual(keys(plain), keys(staged))

    def test_a_name_the_manifest_does_not_list_is_an_error(self):
        with self.assertRaises(lib.BuildError):
            lib.stage_manifest(self.manifest_text(lib.MANIFEST_OS), lib.SRC, {"NOSUCH.PRG": "/exp/x"})

    def test_missing_normal_outputs_are_named_before_anything_is_built(self):
        with tempfile.TemporaryDirectory(prefix="bc8186-disc-") as tmp:
            src = os.path.join(tmp, "src")
            os.makedirs(os.path.join(src, "bdos"))
            shutil.copyfile(os.path.join(lib.SRC, lib.MANIFEST_OS), os.path.join(src, lib.MANIFEST_OS))
            exp = os.path.join(tmp, "bdos.prg")
            with open(exp, "wb") as handle:
                handle.write(b"x")
            out = os.path.join(tmp, "out")
            with self.assertRaises(lib.BuildError) as caught:
                lib.build_disc(out, lib.MANIFEST_OS, "os.bdd", {"BDOS.SYS": exp}, src=src)
            self.assertIn("LS.PRG", str(caught.exception))
            self.assertNotIn("BDOS.SYS", str(caught.exception))
            self.assertFalse(os.path.exists(os.path.join(out, "os.bdd")))

    def test_a_disc_is_built_from_fixture_files_with_the_swapped_one_inside(self):
        with tempfile.TemporaryDirectory(prefix="bc8186-disc-") as tmp:
            src = os.path.join(tmp, "src")
            os.makedirs(src)
            manifest = ("BOOTSECT.BIN  boot.sector  SR  role=boot at=0/0 max=1\n"
                        "DISC.CAT  -  SR  role=catalog at=0/1 max=31\n"
                        "BDOS.SYS  bdos.prg  SR  role=system at=2/0 max=160\n"
                        "LS.PRG  ls.prg  SRX  at=12/0\n")
            with open(os.path.join(src, "t.bddmanifest"), "w") as handle:
                handle.write(manifest)
            files = {"boot.sector": bytes(124) + bytes([0xBD, 0x05, 0x01, 0x01]), "bdos.prg": b"\x01" * 200, "ls.prg": b"\x02" * 50}
            for name, data in files.items():
                with open(os.path.join(src, name), "wb") as handle:
                    handle.write(data)
            exp = os.path.join(tmp, "exp.prg")
            with open(exp, "wb") as handle:
                handle.write(b"\x09" * 300)
            image = lib.build_disc(os.path.join(tmp, "out"), "t.bddmanifest", "t.bdd", {"BDOS.SYS": exp}, src=src)
            with open(image, "rb") as handle:
                data = handle.read()
            self.assertIn(b"\x09" * 300, data)
            self.assertNotIn(b"\x01" * 200, data)
            self.assertIn(b"\x02" * 50, data)

    def test_a_disc_is_built_when_the_folders_have_spaces_in_their_names(self):
        with tempfile.TemporaryDirectory(prefix="bc8186 disc ") as tmp:
            src = os.path.join(tmp, "my src")
            os.makedirs(src)
            manifest = ("BOOTSECT.BIN  boot.sector  SR  role=boot at=0/0 max=1\n"
                        "DISC.CAT  -  SR  role=catalog at=0/1 max=31\n"
                        "BDOS.SYS  bdos.prg  SR  role=system at=2/0 max=160\n"
                        "LS.PRG  ls.prg  SRX  at=12/0\n")
            with open(os.path.join(src, "t.bddmanifest"), "w") as handle:
                handle.write(manifest)
            files = {"boot.sector": bytes(124) + bytes([0xBD, 0x05, 0x01, 0x01]), "bdos.prg": b"\x01" * 200, "ls.prg": b"\x02" * 50}
            for name, data in files.items():
                with open(os.path.join(src, name), "wb") as handle:
                    handle.write(data)
            exp = os.path.join(tmp, "exp dir", "exp.prg")
            os.makedirs(os.path.dirname(exp))
            with open(exp, "wb") as handle:
                handle.write(b"\x09" * 300)
            image = lib.build_disc(os.path.join(tmp, "out dir"), "t.bddmanifest", "t.bdd", {"BDOS.SYS": exp}, src=src)
            with open(image, "rb") as handle:
                data = handle.read()
            self.assertIn(b"\x09" * 300, data)
            self.assertNotIn(b"\x01" * 200, data)
            self.assertIn(b"\x02" * 50, data)


if __name__ == "__main__":
    unittest.main()
