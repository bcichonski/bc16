"""Tests of scripts/check_memory_map.py. The real build happens in a temp copy of the sources
(the ROM, the boot loader, the library objects, then the linked kernel and programs, all with
--map, in parallel subprocesses, and BDOS.SYS with bdos128.py); the repo tree is never written to.
The failing cases use hand-written maps and an edited copy of src/bdos/bdioh.h.
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import concurrent.futures
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import check_memory_map  # noqa: E402
import code_size  # noqa: E402

ROOT = check_memory_map.ROOT
ASM = os.path.join(ROOT, "src", "bc81asmc", "bc81asmc.py")
BC = os.path.join(ROOT, "src", "bc", "bc.py")
BLINK = os.path.join(ROOT, "src", "blink.py")
sys.path.insert(0, os.path.join(ROOT, "src"))
import bcos_rom  # noqa: E402  (the ROM: bcos.basm and its modules, linked; G18)
import bdos128  # noqa: E402  (BDOS.SYS: installer, common code, page 0 and the kernel)


def map_text(org, end, symbols):
    lines = ["; bc81asmc map x.basm", "; org 0x%04x end 0x%04x" % (org, end)]
    lines += ["0x%04x label %s" % (value, name) for name, value in sorted(symbols.items(), key=lambda s: s[1])]
    return "\n".join(lines) + "\n"


GOOD = {
    "bcos": (0x0000, 0x0c00, {"os_metacall": 0x0008, "os_metatab": 0x000c, "user_mem": 0x0d00}),
    "boot": (0x0e00, 0x0e50, {"bd_end": 0x0e50}),
    "bdos": (0x0280, 0x3acf, {"__end": 0x3acf}),
    "bdos7": (0, 0x0280, {"os_metacall": 8, "os_metatab": 12, "os_bdiocall_slot": 0x007a}),
    "bdoscom": (0xfe40, 0xffff, {"com_call": 0xfe40, "com_start": 0xfe62, "com_run": 0xfe6d,
                                "com_eject": 0xfe90, "com_fatal": 0xfebf}),
    "bdosinst": (0x0f00, 0x1041, {}),
    **{name: (0x4000, 0x4100, {"F_main": 0x4000})
       for name in ("ls", "cp", "rm", "cat", "cha", "format", "helloworld")},
}


def run_check(root):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = check_memory_map.main(["--root", root])
    return code, out.getvalue()


def run(command, cwd):
    completed = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        raise RuntimeError("%s failed: %s %s" % (command, completed.stdout, completed.stderr))


def build_rom(bcos_dir):
    build = bcos_rom.build(bcos_dir)
    if not build.ok:
        raise RuntimeError("bcos_rom build failed: %s" % build.text)


def build_object(folder, name):
    """The object of a hand-written module or of a B source, beside it."""
    if os.path.isfile(os.path.join(folder, name + ".basm")):
        run([sys.executable, ASM, "--obj", os.path.join(folder, name + ".basm")], folder)
    else:
        run([sys.executable, BC, "--obj", os.path.join(folder, name + ".b")], os.path.join(ROOT, "src", "bc"))


def link_program(folder, lib, name):
    path = os.path.join(folder, name)
    run([sys.executable, BLINK, path, "--lib", lib, "--map", path + ".map"], folder)


class SyntheticMaps(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="test_check_memory_map_")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "src", "bc81asmc", "bcOS"))
        os.makedirs(os.path.join(self.root, "src", "bdos"))
        os.makedirs(os.path.join(self.root, "src", "build", "bdos128"))
        self.header = os.path.join(self.root, "src", "bdos", "bdioh.h")
        shutil.copyfile(os.path.join(ROOT, "src", "bdos", "bdioh.h"), self.header)
        for key in GOOD:
            self.put(key)

    def path(self, key):
        folder = {"bcos": os.path.join("bc81asmc", "bcOS"),
                  **dict.fromkeys(("bdos7", "bdoscom", "bdosinst"), os.path.join("build", "bdos128"))}
        return os.path.join("src", folder.get(key, "bdos"), key + ".map")

    def put(self, key, org=None, end=None, **symbols):
        good_org, good_end, good_symbols = GOOD[key]
        merged = dict(good_symbols)
        merged.update(symbols)
        text = map_text(good_org if org is None else org, good_end if end is None else end, merged)
        with open(os.path.join(self.root, self.path(key)), "w", encoding="utf8", newline="") as handle:
            handle.write(text)

    def assert_fails(self, *needles):
        code, out = run_check(self.root)
        self.assertEqual(code, 1, out)
        for needle in needles:
            self.assertIn(needle, out)

    def test_good_maps_pass(self):
        code, out = run_check(self.root)
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)

    def test_os_metacall_moved(self):
        self.put("bcos", os_metacall=0x0009)
        self.assert_fails("bcos.map", "os_metacall")

    def test_os_metatab_moved(self):
        self.put("bcos", os_metatab=0x000d)
        self.assert_fails("bcos.map", "os_metatab")

    def test_bcos_org_moved(self):
        self.put("bcos", org=0x0001)
        self.assert_fails("bcos.map", "org")

    def test_bcos_end_past_limit(self):
        self.put("bcos", end=0x0d81)
        self.assert_fails("bcos.map", "end")

    def test_user_mem_past_limit(self):
        self.put("bcos", user_mem=0x0d81)
        self.assert_fails("bcos.map", "user_mem")

    def test_boot_end_past_limit(self):
        self.put("boot", bd_end=0x0e81)
        self.assert_fails("boot.map", "bd_end")

    def test_boot_org_moved(self):
        self.put("boot", org=0x0e01)
        self.assert_fails("boot.map", "org")

    def test_bdos_org_moved(self):
        self.put("bdos", org=0x0281)
        self.assert_fails("bdos.map", "org")

    def test_program_not_at_4000(self):
        for org in (0x4001, 0x6000):
            with self.subTest(org=org):
                self.put("ls", org=org, end=org + 0x100)
                self.assert_fails("ls.map", "org")

    def test_missing_bdos_map(self):
        os.remove(os.path.join(self.root, self.path("bdos")))
        self.assert_fails("bdos.map", "missing")

    def test_missing_bcos_and_boot_maps(self):
        os.remove(os.path.join(self.root, self.path("bcos")))
        os.remove(os.path.join(self.root, self.path("boot")))
        self.assert_fails("bcos.map", "boot.map")

    def test_no_program_map(self):
        for name in check_memory_map.PROGRAMS:
            os.remove(os.path.join(self.root, self.path(name)))
        self.assert_fails("program map")

    def test_missing_symbol_is_a_violation(self):
        text = map_text(0x0000, 0x0c00, {"os_metatab": 0x000c, "user_mem": 0x0d00})
        with open(os.path.join(self.root, self.path("bcos")), "w", encoding="utf8") as handle:
            handle.write(text)
        self.assert_fails("os_metacall")

    def test_one_line_per_violation(self):
        self.put("bcos", os_metacall=0x0009, os_metatab=0x000d)
        code, out = run_check(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(sum("bcos.map" in line for line in out.splitlines()), 2)

    def test_malformed_map_is_reported(self):
        with open(os.path.join(self.root, self.path("boot")), "w", encoding="utf8") as handle:
            handle.write("garbage\n")
        self.assert_fails("boot.map", "unreadable")


class LinkedBdosMap(unittest.TestCase):
    """The kernel is linked with blink.py --map: its __end must stay below 0x3ad0."""

    setUp = SyntheticMaps.setUp
    path = SyntheticMaps.path
    put = SyntheticMaps.put
    assert_fails = SyntheticMaps.assert_fails

    def put_linked(self, end):
        text = map_text(0x0280, end, {"F_main": 0x0280, "__end": end})
        with open(os.path.join(self.root, self.path("bdos")), "w", encoding="utf8", newline="") as handle:
            handle.write(text)

    def test_linked_map_passes(self):
        self.put_linked(0x3acf)
        code, out = run_check(self.root)
        self.assertEqual(code, 0, out)

    def test_linked_map_end_at_limit_fails(self):
        self.put_linked(0x3ad0)
        self.assert_fails("bdos.map", "__end")

    def test_linked_map_end_over_limit_fails(self):
        self.put_linked(0x4000)
        self.assert_fails("__end")


class FreshBuild(unittest.TestCase):
    def test_fresh_build_satisfies_the_memory_map(self):
        tmp = tempfile.mkdtemp(prefix="test_check_memory_map_build_")
        self.addCleanup(shutil.rmtree, tmp, True)
        bcos_dir = os.path.join(tmp, "src", "bc81asmc", "bcOS")
        bdos_dir = os.path.join(tmp, "src", "bdos")
        os.makedirs(bcos_dir)
        os.makedirs(bdos_dir)
        parts_dir = os.path.join(bdos_dir, "bc128")
        lib_dir = os.path.join(tmp, "src", "bc")
        os.makedirs(parts_dir)
        os.makedirs(lib_dir)
        src_bdos = os.path.join(ROOT, "src", "bdos")
        generated = {name[:-2] + ".basm" for name in os.listdir(src_bdos) if name.endswith(".b")}
        for source, target in ((src_bdos, bdos_dir), (os.path.join(src_bdos, "bc128"), parts_dir)):
            for name in os.listdir(source):
                if name.endswith((".b", ".h", ".basm")) and name not in generated:
                    shutil.copyfile(os.path.join(source, name), os.path.join(target, name))
        shutil.copyfile(os.path.join(ROOT, "src", "bc", "runtime.basm"), os.path.join(lib_dir, "runtime.basm"))
        bcos_rom.copy_sources(bcos_dir)
        programs = sorted(key[len("bdos/"):] for key in code_size.discover(ROOT) if key.startswith("bdos/"))
        self.assertIn("bdos", programs)
        libraries = [name[:-2] for name in os.listdir(bdos_dir) if name.endswith(".h")]
        modules = [name[:-5] for name in os.listdir(bdos_dir) if name.endswith("a.basm")]

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [pool.submit(build_rom, bcos_dir),
                    pool.submit(run, [sys.executable, ASM, "--map", os.path.join(bdos_dir, "boot.map"),
                                      os.path.join(bdos_dir, "boot.basm")], bdos_dir),
                    pool.submit(build_object, lib_dir, "runtime")]
            jobs += [pool.submit(build_object, bdos_dir, name) for name in {*libraries, *modules, *programs}]
            for job in jobs:
                job.result()
            for job in [pool.submit(link_program, bdos_dir, lib_dir, name) for name in programs]:
                job.result()
        system = bdos128.build(os.path.join(tmp, "src", "build", "bdos128"), os.path.join(tmp, "src"))
        self.assertTrue(system.ok, system.text)

        code, out = run_check(tmp)
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)


PARTS_AND_PROGRAMS = {name: info for name, info in GOOD.items() if name not in ("bcos", "boot")}


class Bdos128Maps(unittest.TestCase):
    """The parts of BDOS.SYS, the programs and the layout addresses in src/bdos/bdioh.h."""

    path = SyntheticMaps.path
    put = SyntheticMaps.put
    assert_fails = SyntheticMaps.assert_fails

    setUp = SyntheticMaps.setUp

    def write_map(self, name, org, end, symbols):
        with open(os.path.join(self.root, self.path(name)), "w", encoding="utf8") as handle:
            handle.write(map_text(org, end, symbols))

    def assert_passes(self):
        code, out = run_check(self.root)
        self.assertEqual(code, 0, out)

    def test_exclusive_ends_and_full_installer_slot(self):
        self.assert_passes()
        self.write_map("bdoscom", 0xfe40, 0xff41, GOOD["bdoscom"][2])
        self.assert_passes()

    def test_origins(self):
        for name, (org, end, symbols) in PARTS_AND_PROGRAMS.items():
            with self.subTest(name=name):
                self.write_map(name, org + 1, end, symbols)
                self.assert_fails(name + ".map", "org")
                self.write_map(name, org, end, symbols)

    def test_additional_program_origin(self):
        self.write_map("extra", 0x6000, 0x6100, {})
        self.assert_fails("extra.map", "org")

    def test_missing_part_or_program(self):
        for name in ("bdos7", "bdos", "bdoscom", "bdosinst", "helloworld"):
            with self.subTest(name=name):
                os.remove(os.path.join(self.root, self.path(name)))
                self.assert_fails(name + ".map", "map missing")
                self.write_map(name, *GOOD[name])

    def test_contract_addresses(self):
        for name in ("bdos7", "bdoscom"):
            org, end, symbols = GOOD[name]
            for label, address in symbols.items():
                with self.subTest(label=label):
                    self.write_map(name, org, end, {**symbols, label: address + 1})
                    self.assert_fails(name + ".map", label)
            self.write_map(name, org, end, symbols)

    def test_part_ends(self):
        for name, bad_end in (("bdos7", 0x0281), ("bdoscom", 0x10000), ("bdosinst", 0x1201)):
            with self.subTest(name=name):
                org, end, symbols = GOOD[name]
                self.write_map(name, org, bad_end, symbols)
                self.assert_fails(name + ".map", "end")
                self.write_map(name, org, end, symbols)

    def test_installer_and_common_together_too_large(self):
        self.write_map("bdosinst", 0x0f00, 0x1042, {})
        self.assert_fails("bdosinst.map", "combined size")

    def test_kernel_end_missing_or_at_limit(self):
        self.write_map("bdos", 0x0280, 0x3500, {})
        self.assert_fails("bdos.map", "__end missing")
        self.write_map("bdos", 0x0280, 0x3ad0, {"__end": 0x3ad0})
        self.assert_fails("bdos.map", "__end expected < 0x3ad0")

    def test_bank_and_common_ranges(self):
        with open(self.header, encoding="utf8") as handle:
            original = handle.readlines()
        for name, bad in (("BDOS7_CODE", 0x0281), ("BDOS7_CODELIMIT", 0x3ad1), ("BDOS7_HEAP", 0x3fff),
                          ("INST_CODE", 0x0f01), ("INST_LEN", 0x0301), ("COM_RUN", 0xfe6e),
                          ("BDIO_USEDMAP_ADDR", 0x3ecf), ("BDIO_USEDMAP_ADDR", 0x3ed1),
                          ("FNAMETEMP_ADDR", 0x3fcf), ("FNAMETEMP_ADDR", 0x3fd1),
                          ("COM_BASE", 0xf7ff), ("COM_STACKTOP", 0xfa00), ("COM_DATA", 0xf9ff),
                          ("BDIO_VAR_LASTERROR", 0xf9ff), ("BDIO_VAR_FATAL_SP", 0xfa4b),
                          ("BDIO_CMDPROMPTADDR", 0xfa54), ("BDIO_TMP_SECTBUF", 0xfa81),
                          ("BDIO_TAB_SCANSECTBUF", 0xfb01), ("BDIO_FDESCBUF_ADDR", 0xfb81),
                          ("BDIO_CHAINADDR", 0xfe14), ("COM_CODE", 0xfe20), ("COM_CODE_END", 0x10000)):
            with self.subTest(name=name, bad=bad):
                prefix = "#define " + name + " "
                with open(self.header, "w", encoding="utf8") as handle:
                    for line in original:
                        handle.write(prefix + hex(bad) + "\n" if line.startswith(prefix) else line)
                self.assert_fails("bdioh.h", name)

    def test_part_end_symbols_must_match_the_map(self):
        for name, label in (("bdos", "__end"), ("bdos7", "__end"),
                            ("bdoscom", "com_end"), ("bdosinst", "inst_common")):
            with self.subTest(name=name):
                org, end, symbols = GOOD[name]
                self.write_map(name, org, end, {**symbols, label: end - 1})
                self.assert_fails(name + ".map", label)
                self.write_map(name, org, end, symbols)

    def test_common_end_must_cover_the_last_entry(self):
        self.write_map("bdoscom", 0xfe40, 0xfebf, GOOD["bdoscom"][2])
        self.assert_fails("bdoscom.map", "end")

    def test_missing_range(self):
        with open(self.header, encoding="utf8") as handle:
            lines = handle.readlines()
        with open(self.header, "w", encoding="utf8") as handle:
            handle.writelines(line for line in lines if not line.startswith("#define BDIO_CHAINADDR "))
        self.assert_fails("bdioh.h", "BDIO_CHAINADDR missing")

    def test_missing_header(self):
        os.remove(self.header)
        self.assert_fails("bdioh.h", "unreadable")


if __name__ == "__main__":
    unittest.main()
