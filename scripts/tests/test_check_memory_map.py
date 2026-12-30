"""Tests of scripts/check_memory_map.py. The real build happens in a temp copy of the sources
(bcOS and boot with the assembler, bdos and every program with bc.py then the assembler, all with
--map, in parallel subprocesses); the repo tree is never written to. The failing cases use
hand-written maps.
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
sys.path.insert(0, os.path.join(ROOT, "src"))
import bcos_rom  # noqa: E402  (the ROM: bcos.basm and its modules, linked; G18)


def map_text(org, end, symbols):
    lines = ["; bc81asmc map x.basm", "; org 0x%04x end 0x%04x" % (org, end)]
    lines += ["0x%04x label %s" % (value, name) for name, value in sorted(symbols.items(), key=lambda s: s[1])]
    return "\n".join(lines) + "\n"


GOOD = {
    "bcos": (0x0000, 0x0c00, {"os_metacall": 0x0008, "os_metatab": 0x000c, "user_mem": 0x0d00}),
    "boot": (0x0e00, 0x0e50, {"bd_end": 0x0e50}),
    "bdos": (0x0f00, 0x5000, {"sys_codeend": 0x5000}),
    "prog": (0x6000, 0x6100, {"main": 0x6000}),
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


def build_program(tmp_bdos, name):
    source = os.path.join(tmp_bdos, name + ".b")
    run([sys.executable, BC, source], os.path.join(ROOT, "src", "bc"))
    run([sys.executable, ASM, "--map", os.path.join(tmp_bdos, name + ".map"),
         os.path.join(tmp_bdos, name + ".basm")], tmp_bdos)


class SyntheticMaps(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="test_check_memory_map_")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "src", "bc81asmc", "bcOS"))
        os.makedirs(os.path.join(self.root, "src", "bdos"))
        for key in GOOD:
            self.put(key)

    def path(self, key):
        return {"bcos": os.path.join("src", "bc81asmc", "bcOS", "bcos.map"),
                "boot": os.path.join("src", "bdos", "boot.map"),
                "bdos": os.path.join("src", "bdos", "bdos.map"),
                "prog": os.path.join("src", "bdos", "ls.map")}[key]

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

    def test_sys_codeend_at_limit(self):
        self.put("bdos", sys_codeend=0x5c00)
        self.assert_fails("bdos.map", "sys_codeend")

    def test_bdos_org_moved(self):
        self.put("bdos", org=0x0f01)
        self.assert_fails("bdos.map", "org")

    def test_program_not_at_6000(self):
        self.put("prog", org=0x6001)
        self.assert_fails("ls.map", "org")

    def test_missing_bdos_map(self):
        os.remove(os.path.join(self.root, self.path("bdos")))
        self.assert_fails("bdos.map", "missing")

    def test_missing_bcos_and_boot_maps(self):
        os.remove(os.path.join(self.root, self.path("bcos")))
        os.remove(os.path.join(self.root, self.path("boot")))
        self.assert_fails("bcos.map", "boot.map")

    def test_no_program_map(self):
        os.remove(os.path.join(self.root, self.path("prog")))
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
    """A blink.py --map bdos.map has no sys_codeend: __end < 0x5c00 is checked instead."""

    setUp = SyntheticMaps.setUp
    path = SyntheticMaps.path
    put = SyntheticMaps.put
    assert_fails = SyntheticMaps.assert_fails

    def put_linked(self, end):
        text = map_text(0x0f00, end, {"F_main": 0x0f00, "__end": end})
        with open(os.path.join(self.root, self.path("bdos")), "w", encoding="utf8", newline="") as handle:
            handle.write(text)

    def test_linked_map_passes(self):
        self.put_linked(0x5bff)
        code, out = run_check(self.root)
        self.assertEqual(code, 0, out)

    def test_linked_map_end_at_limit_fails(self):
        self.put_linked(0x5c00)
        self.assert_fails("bdos.map", "__end")

    def test_linked_map_end_over_limit_fails(self):
        self.put_linked(0x6000)
        self.assert_fails("__end")


class FreshBuild(unittest.TestCase):
    def test_fresh_build_satisfies_the_memory_map(self):
        tmp = tempfile.mkdtemp(prefix="test_check_memory_map_build_")
        self.addCleanup(shutil.rmtree, tmp, True)
        bcos_dir = os.path.join(tmp, "src", "bc81asmc", "bcOS")
        bdos_dir = os.path.join(tmp, "src", "bdos")
        os.makedirs(bcos_dir)
        os.makedirs(bdos_dir)
        src_bdos = os.path.join(ROOT, "src", "bdos")
        for name in os.listdir(src_bdos):
            if name.endswith((".b", ".h")) or name == "boot.basm":
                shutil.copyfile(os.path.join(src_bdos, name), os.path.join(bdos_dir, name))
        bcos_rom.copy_sources(bcos_dir)
        programs = sorted(key[len("bdos/"):] for key in code_size.discover(ROOT) if key.startswith("bdos/"))
        self.assertIn("bdos", programs)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [pool.submit(build_rom, bcos_dir),
                    pool.submit(run, [sys.executable, ASM, "--map", os.path.join(bdos_dir, "boot.map"),
                                      os.path.join(bdos_dir, "boot.basm")], bdos_dir)]
            jobs += [pool.submit(build_program, bdos_dir, name) for name in programs]
            for job in jobs:
                job.result()

        code, out = run_check(tmp)
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)


GOOD128 = {
    "bdos7": (0, 0x0280, {"os_metacall": 8, "os_metatab": 12, "os_bdiocall_slot": 0x007a}),
    "bdos": (0x0280, 0x3acf, {"__end": 0x3acf}),
    "bdoscom": (0xfe40, 0xffff, {"com_call": 0xfe40, "com_start": 0xfe62, "com_run": 0xfe6d,
                                "com_eject": 0xfe90, "com_fatal": 0xfebf}),
    "bdosinst": (0x0f00, 0x1041, {}),
    **{name: (0x6000, 0x6100, {}) for name in ("ls", "cp", "rm", "cat", "cha", "format", "helloworld")},
}


class Bdos128Maps(unittest.TestCase):
    path = SyntheticMaps.path
    put = SyntheticMaps.put
    assert_fails = SyntheticMaps.assert_fails

    def setUp(self):
        SyntheticMaps.setUp(self)
        self.folder = os.path.join(self.root, "src", "build", "bdos128")
        layout = os.path.join("src", "bdos", "bc128", "layout.h")
        self.header = os.path.join(self.root, layout)
        os.makedirs(os.path.dirname(self.header))
        shutil.copyfile(os.path.join(ROOT, layout), self.header)

    def write_map(self, name, org, end, symbols):
        with open(os.path.join(self.folder, name + ".map"), "w", encoding="utf8") as handle:
            handle.write(map_text(org, end, symbols))

    def synthetic_build(self):
        os.makedirs(self.folder)
        for name, info in GOOD128.items():
            self.write_map(name, *info)

    def assert_passes(self, summary):
        code, out = run_check(self.root)
        self.assertEqual(code, 0, out)
        self.assertIn(summary, out)

    def test_not_built(self):
        self.assert_passes("128 layout not built")

    def test_real_128_build(self):
        run([sys.executable, os.path.join(ROOT, "src", "bdos128.py"), "--out", self.folder], ROOT)
        self.assert_passes("128 layout OK")

    def test_exclusive_ends_and_full_installer_slot(self):
        self.synthetic_build()
        self.assert_passes("128 layout OK")
        self.write_map("bdoscom", 0xfe40, 0xff41, GOOD128["bdoscom"][2])
        self.assert_passes("128 layout OK")

    def test_origins(self):
        self.synthetic_build()
        for name, (org, end, symbols) in GOOD128.items():
            with self.subTest(name=name):
                self.write_map(name, org + 1, end, symbols)
                self.assert_fails(name + ".map", "org")
                self.write_map(name, org, end, symbols)

    def test_additional_program_origin(self):
        self.synthetic_build()
        self.write_map("extra", 0x4000, 0x4100, {})
        self.assert_fails("extra.map", "org")

    def test_missing_part_or_program(self):
        self.synthetic_build()
        for name in ("bdos7", "bdos", "bdoscom", "bdosinst", "helloworld"):
            with self.subTest(name=name):
                os.remove(os.path.join(self.folder, name + ".map"))
                self.assert_fails(name + ".map", "map missing")
                self.write_map(name, *GOOD128[name])

    def test_contract_addresses(self):
        self.synthetic_build()
        for name in ("bdos7", "bdoscom"):
            org, end, symbols = GOOD128[name]
            for label, address in symbols.items():
                with self.subTest(label=label):
                    self.write_map(name, org, end, {**symbols, label: address + 1})
                    self.assert_fails(name + ".map", label)
            self.write_map(name, org, end, symbols)

    def test_part_ends(self):
        self.synthetic_build()
        for name, bad_end in (("bdos7", 0x0281), ("bdoscom", 0x10000), ("bdosinst", 0x1201)):
            with self.subTest(name=name):
                org, end, symbols = GOOD128[name]
                self.write_map(name, org, bad_end, symbols)
                self.assert_fails(name + ".map", "end")
                self.write_map(name, org, end, symbols)

    def test_installer_and_common_together_too_large(self):
        self.synthetic_build()
        self.write_map("bdosinst", 0x0f00, 0x1042, {})
        self.assert_fails("bdosinst.map", "combined size")

    def test_kernel_end_missing_or_at_limit(self):
        self.synthetic_build()
        self.write_map("bdos", 0x0280, 0x3500, {})
        self.assert_fails("bdos.map", "__end missing")
        self.write_map("bdos", 0x0280, 0x3ad0, {"__end": 0x3ad0})
        self.assert_fails("bdos.map", "__end expected < 0x3ad0")

    def test_bank_and_common_ranges(self):
        self.synthetic_build()
        with open(self.header, encoding="utf8") as handle:
            original = handle.readlines()
        for name, bad in (("BDIO_USEDMAP_ADDR", 0x3ecf), ("BDIO_USEDMAP_ADDR", 0x3ed1),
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
                self.assert_fails("layout.h", name)

    def test_part_end_symbols_must_match_the_map(self):
        self.synthetic_build()
        for name, label in (("bdos", "__end"), ("bdos7", "__end"),
                            ("bdoscom", "com_end"), ("bdosinst", "inst_common")):
            with self.subTest(name=name):
                org, end, symbols = GOOD128[name]
                self.write_map(name, org, end, {**symbols, label: end - 1})
                self.assert_fails(name + ".map", label)
                self.write_map(name, org, end, symbols)

    def test_common_end_must_cover_the_last_entry(self):
        self.synthetic_build()
        self.write_map("bdoscom", 0xfe40, 0xfebf, GOOD128["bdoscom"][2])
        self.assert_fails("bdoscom.map", "end")

    def test_missing_range(self):
        self.synthetic_build()
        with open(self.header, encoding="utf8") as handle:
            lines = handle.readlines()
        with open(self.header, "w", encoding="utf8") as handle:
            handle.writelines(line for line in lines if not line.startswith("#define BDIO_CHAINADDR "))
        self.assert_fails("layout.h", "BDIO_CHAINADDR missing")

    def test_missing_header(self):
        self.synthetic_build()
        os.remove(self.header)
        self.assert_fails("layout.h", "unreadable")


if __name__ == "__main__":
    unittest.main()
