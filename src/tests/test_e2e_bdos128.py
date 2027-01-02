"""Boot the banked bdos on bc128, including calls with non-default mappings."""
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import e2e_harness as h
import ftool_mkdisc
import legacy_disc

SRC = Path(h.SRC)
BDOS = SRC / "bdos"
DISK = SRC / "os.bdd"
ROUND_TRIP = "cp test.b b:copy.b\ncp b:copy.b back.b\n"
HEADER = """#code 0x4000
#heap 0xe000
#include std.b
#include bdosh.b
#include stdio.b
#include bdioh.h
#link banks
word ports()
byte high(byte mapping)
byte low(byte mapping)
word slottwo()
word nested(word stub)
word stackptr()
byte jump(word target)
"""

# ports() packs port 6 then port 4. Both raw calls must restore the program's
# frame register from its own head before returning to B (as F_bdio_call does).
BANKS = """\
.global F_ports
.global F_high
.global F_low
.global F_slottwo
.global F_nested
.global F_stackptr
.global F_jump
.extern sys_stackhead
.extern peek16
.extern stackvar8gt8
.extern stackvar8gt16
.def metacall, 0x0008
.sect F_ports
F_ports:        mov di, 0x06
                in a, #di
                mov cs, a
                mov di, 0x04
                in a, #di
                mov ci, a
                ret
.sect F_high
F_high:         mov a, 0x00
                cal :stackvar8gt8
                mov a, ci
                mov di, 0x04
                out #di, a
                ret
.sect F_low
F_low:          mov a, 0x00
                cal :stackvar8gt8
                mov a, ci
                mov di, 0x06
                out #di, a
                ret
.sect F_stackptr
F_stackptr:     mov cs, ss
                mov ci, si
                ret
.sect F_jump
F_jump:         mov a, 0x00
                cal :stackvar8gt16
                xor a
                jmp z, csci
.sect F_slottwo
; Read a sector into bank 5 in slot 2; the program's own code is in slot 1.
F_slottwo:      mov di, 0x04
                mov a, 0x53
                out #di, a
                mov csci, 0x0000
                mov dsdi, 0x8000
                mov a, 0x00
                mov f, 0x37
                cal :metacall
; Return the observed high mapping in cs and the sector status in ci.
                mov di, 0x04
                in a, #di
                mov cs, a
                mov a, 0x23
                out #di, a
                psh cs
                psh ci
                mov dsdi, :sys_stackhead
                cal :peek16
                mov xsxi, csci
                pop ci
                pop cs
                ret
.sect F_nested
; Call the address saved from bank 0, even though page 0 is now bank 7.
F_nested:       mov a, 0x00
                cal :stackvar8gt16
                mov es, cs
                mov ei, ci
                mov di, 0x06
                mov a, 0x71
                out #di, a
                mov csci, 0x0000
                mov dsdi, 0x8000
                mov a, 0x00
                mov f, 0x37
                cal esei
                psh cs
                psh ci
                mov dsdi, :sys_stackhead
                cal :peek16
                mov xsxi, csci
                pop ci
                pop cs
                ret
"""

DUMP = """
byte dump(word addr)
{
    byte i;
    i <- 0;
    while(i < 128)
    {
        putb(peek8(addr + i));
        i <- i + 1;
    }
    putnl();
    return 0;
}
"""

WINDOWS = DUMP + """
byte main()
{
    word stub;
    word result;
    stub <- #(0x007a);
    printf("entry %w stub %w%n", ports(), stub);
    if(stub != 0xfe40) { return 1; }

    mfill(0x8000, 128, 0xa5);
    result <- slottwo();
    printf("slot2 %w%n", result);
    dump(0x8000);
    high(0x53);
    dump(0x8000);
    high(0x23);

    mzero(0x8000, 128);
    result <- nested(stub);
    printf("nested %w ports %w%n", result, ports());
    low(0x01);
    dump(0x8000);
    return 0;
}
"""

# Exercise the numerical ABI twice. Check both ports around each individual
# call, including the calls which prepare or clean up another operation.
CALLS = DUMP + """
byte check(byte code, word first, word second, word expected)
{
    word before;
    word result;
    word after;
    before <- ports();
    result <- bdio_call(code, first, second);
    after <- ports();
    if(before != after || result != expected)
    {
        printf("bad %x: %w -> %w got %w want %w%n",
            code, before, after, result, expected);
    }
    return 0;
}

byte exercise(word rng)
{
    word name;
    name <- "SCRATCH DAT";
    printf("calls %w%n", ports());
    check(0x00, 0, 0x8000, 0);
    check(0x02, 0x0100, 0, 0);
    check(0x03, 0, 0, 1);
    check(0x01, 0x07ff, 0x8000, 0);
    mzero(0x8000, 128);
    check(0x00, 0x07ff, 0x8000, 0);
    dump(0x8000);
    check(0x02, 0, 0, 0);
    check(0x03, 0, 0, 0);

    check(0x14, name, 0x0300, 0);
    check(0x11, name, 0, 0x10);
    check(0x13, 0x1001, 0x8000, 1);
    check(0x15, 0x10, 0, 0x10);
    check(0x17, name, 0x0100, 0);
    check(0x11, name, 0, 0xe4);
    check(0x10, name, 0, 0x20);
    mzero(0x8000, 128);
    check(0x12, 0x2001, 0x8000, 1);
    dump(0x8000);
    check(0x15, 0x20, 0, 0x20);
    check(0x16, name, 0, 0);

    check(0x14, name, 0x0300, 0);
    check(0x11, name, 1, 0x10);
    poke16(BDIO_VAR_PMEMBUF_LEN, 7);
    check(0x19, 0x1000, "banking", 7);
    check(0x15, 0x10, 0, 0x10);
    check(0x10, name, 1, 0x20);
    mzero(0x8000, 128);
    check(0x18, 0x2000, 0x8000, 7);
    putsnl(0x8000);
    check(0x15, 0x20, 0, 0x20);
    check(0x16, name, 0, 0);
    check(0x1a, 0, 0, rng);
    check(0x1b, "hellowrd", 0, 8);
    return 0;
}

byte main()
{
    exercise(@FIRST@);
    mfill(0x8000, 128, 0xcd);
    high(0x43);
    exercise(@SECOND@);
    high(0x23);
    dump(0x8000);
    high(0x43);
    putsnl(0x8000);
    return 0;
}
"""

BUFFERS = DUMP + """
byte prime(word name)
{
    byte handle;
    word count;
    handle <- bdio_fbinopenr(name, 1);
    count <- bdio_fbinbufread(handle, 0x8000, 1);
    printf("open %x read %w first %x%n", handle, count, peek8(0x8000));
    return 0;
}

byte main()
{
    byte handle;
    prime("ONE     DAT");
    prime("TWO     DAT");
    prime("THREE   DAT");
    prime("FOUR    DAT");
    printf("create %x%n", bdio_fcreate("OUT     DAT", 3));
    handle <- bdio_fbinopenw("OUT     DAT", 1);
    printf("writer %x wrote %w%n", handle,
        bdio_fbinbufwrite(handle, "pending", 7));
    printf("between %x%n", bdio_fcreate("EXTRA   DAT", 3));
    handle <- 0x20;
    while(handle < 0x24)
    {
        printf("read %w%n", bdio_fbinbufread(handle, 0x8000, 127));
        poke8(0x807f, 0);
        dump(0x8000);
        bdio_fclose(handle);
        handle <- handle + 1;
    }
    printf("close %x%n", bdio_fclose(0x10));
    return 0;
}
"""

DEEP = """
word descend(word depth)
{
    if(depth = 0) { return stackptr(); }
    return descend(depth - 1);
}

byte main()
{
    word bottom;
    bottom <- descend(300);
    printf("bottom %w drive %x%n", bottom, bdio_getdrive());
    return 0;
}
"""


def symbols(path):
    return {name: int(addr, 16) for addr, name in re.findall(
        r"^(0x\w+) \w+ (\w+)$", path.read_text(), re.M)}


def hexline(data):
    return data.hex().upper()


class Bdos128Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.disk = shutil.copyfile(DISK, self.folder / "probe.bdd")
        self.rom = symbols(SRC / "bc81asmc/bcOS/bcos.map")
        machine = patch.dict(os.environ, {h.MACHINE_ENV: "bc128"})
        machine.start()
        self.addCleanup(machine.stop)

    def tool(self, script, *args):
        result = subprocess.run([sys.executable, SRC / script, *args],
                                cwd=self.folder, capture_output=True, timeout=60)
        if result.returncode:
            self.fail((result.stdout + result.stderr).decode("latin-1")[-3000:])

    def install(self, name, source):
        for pattern in ("*.h", "*.o"):
            for lib in BDOS.glob(pattern):
                shutil.copy(lib, self.folder)
        shutil.copy(SRC / "bc/runtime.o", self.folder)
        (self.folder / "banks.basm").write_text(BANKS, encoding="ascii")
        self.tool("bc81asmc/bc81asmc.py", "--obj", "banks.basm")
        (self.folder / (name + ".b")).write_text(HEADER + source, encoding="ascii")
        self.tool("bc/bc.py", "--obj", name + ".b")
        self.tool("blink.py", name, "--lib", self.folder, "--map", name + ".map")
        image = (self.folder / (name + ".prg")).read_bytes()
        h.disc_put(self.disk, name.upper() + ".PRG", image)
        return image, symbols(self.folder / (name + ".map"))

    def session(self, commands, disk=None, **options):
        keys = self.folder / "keys.txt"
        keys.write_bytes(commands.encode("ascii"))
        disk = disk or self.disk
        out = h.run_session(self.id(), keys, disks={"a": disk, "b": DISK},
                            max_instructions=15000000, **options)
        return out.decode("latin-1")

    def check_copies(self, paths):
        original = h.read_file(DISK, "TEST.B")[1]
        for drive, name in (("a", "TEST.B"), ("b", "COPY.B"), ("a", "BACK.B")):
            self.assertEqual(original, h.read_file(paths[drive], name)[1])

    def test_boot_and_round_trip(self):
        out = self.session(ROUND_TRIP + "exit\n", inspect=self.check_copies)
        self.assertIn("A>cp test.b b:copy.b", out)
        self.assertIn("A>exit\n\rbye!", out)

    def test_shell_matches_legacy(self):
        commands = "ls -a\nhellowrd\n" + ROUND_TRIP + "rm test.b\nexit\n"

        def inspect(paths):
            with self.assertRaises(KeyError):
                h.read_file(paths["a"], "TEST.B")
            for drive, name in (("b", "COPY.B"), ("a", "BACK.B")):
                self.assertEqual(h.read_file(DISK, "TEST.B")[1],
                                 h.read_file(paths[drive], name)[1])

        outputs = []
        legacy = legacy_disc.unpack_to(str(self.folder / "legacy.bdd"))
        for disk in (legacy, DISK):
            out = self.session(commands, disk=disk, inspect=inspect)
            self.assertIn("A>ls -a", out)
            self.assertIn("BDOS    .SYS", out)
            self.assertIn("Hello world!", out)
            self.assertIn("A>exit\n\rbye!", out)
            self.assertNotIn("error", out)
            self.assertRegex(out, r"[0-9A-F]{4} bytes free")
            # the programs differ in size, so each listing is checked against its own catalog
            for entry in h.read_catalog(disk):
                attributes = "".join(letter if entry.attributes & bit else "-"
                                     for letter, bit in ((a, ftool_mkdisc.ATTRIBUTES[a]) for a in "SRWX"))
                self.assertIn("%-8s.%-3s %s %04X %02X %02X %02X" % (
                    entry.name, entry.ext, attributes, entry.length * h.SECTOR_SIZE,
                    entry.track, entry.sector, entry.length), out)
            masked = h.apply_masks(out.replace("\r", "").encode("latin-1"), h.DISC_MASKS).decode("latin-1")
            masked = masked.replace("bDOS 1.5 shell", "bDOS 1.1 shell")
            outputs.append(re.sub(r"[0-9A-F]{4} bytes free", "bytes free", masked))
        self.assertEqual(*outputs)

    def test_calls_and_slot_two_file_read(self):
        rng = random.Random(306)
        first, second = [hex(rng.randint(0, 255) * 256 + rng.randint(0, 255))
                         for _ in range(2)]
        self.install("calls", CALLS.replace("@FIRST@", first).replace("@SECOND@", second))
        boot = DISK.read_bytes()[:128]

        def inspect(paths):
            self.assertEqual(boot, h.read_bytes(paths["b"])[-128:])
            with self.assertRaises(KeyError):
                h.read_file(paths["a"], "SCRATCH.DAT")

        out = self.session("calls\nexit\n", seed=306, inspect=inspect)
        self.assertNotIn("bad ", out)
        sector = hexline(boot)
        for mapping in ("0123", "0143"):
            self.assertIn(f"calls {mapping}\n\r{sector}\n\r{sector}\n\rbanking", out)
        self.assertIn("CD" * 128 + "\n\rbanking", out)
        self.assertRegex(out, r"A>hellowrd\s+Hello world!\s+10\s+A>exit")

    def test_slot_one_sector_and_nested_stub(self):
        self.install("windows", WINDOWS)
        out = self.session("windows\nexit\n")
        boot = hexline(DISK.read_bytes()[:128])
        self.assertIn("entry 0123 stub FE40", out)
        self.assertIn("slot2 5300\n\r" + "A5" * 128 + "\n\r" + boot, out)
        self.assertIn("nested 0000 ports 7123\n\r" + boot, out)

    def test_five_live_buffers_survive_create(self):
        self.install("buffers", BUFFERS)
        files = ["ONE", "TWO", "THREE", "FOUR"]
        expected = []
        for handle, name in enumerate(files, 0x20):
            data = bytes(range(handle, handle + 128))
            h.disc_put(self.disk, name + ".DAT", data)
            expected.append(f"open {handle:02X} read 0001 first {data[0]:02X}")

        def inspect(paths):
            self.assertEqual(b"pending" + bytes(121), h.read_file(paths["a"], "OUT.DAT")[1])
            h.read_file(paths["a"], "EXTRA.DAT")

        out = self.session("buffers\nexit\n", inspect=inspect)
        expected += ["create 00", "writer 10 wrote 0007", "between 00"]
        for name in files:
            data = h.read_file(self.disk, name + ".DAT")[1]
            expected += ["read 007F", hexline(data[1:] + b"\0")]
        self.assertIn("\n\r".join(expected + ["close 10"]), out)

    def test_deep_stack_then_round_trip(self):
        self.install("deep", DEEP)
        out = self.session("deep\n" + ROUND_TRIP + "exit\n", inspect=self.check_copies)
        match = re.search(r"bottom ([0-9A-F]{4}) drive 00", out)
        self.assertIsNotNone(match, out)
        self.assertLess(int(match[1], 16), 0xf800)
        self.assertIn("bye!", out)

    def test_chained_command_runs_once_before_next_typed_command(self):
        self.install("next", """
byte main()
{
    printf("queued %x%n", bdio_chain("hellowrd"));
    return 0;
}
""")
        out = self.session("next\nls -a\nexit\n")
        self.assertRegex(out, r"A>next[.\s]+queued 08\s+A>hellowrd\s+"
                              r"Hello world!\s+10\s+A>ls -a")
        self.assertEqual(1, out.count("A>hellowrd"))
        self.assertEqual(1, out.count("Hello world!"))
        self.assertIn("BDOS    .SYS", out.split("A>ls -a", 1)[1])
        self.assertIn("A>exit\n\rbye!", out)

    def test_program_fatal_drops_chain_and_returns_to_prompt(self):
        image, labels = self.install("boom", """
byte crash()
{
    asm 0x11, 0x5a, 0xa8, :fatal;
    putsnl("unreachable");
    return 0;
}

byte main()
{
    if(peek8(BDIO_CMDPROMPTADDR + 5) = 'D') { high(0x43); }
    printf("ports %w queued %x%n", ports(), bdio_chain("stale"));
    crash();
    putsnl("unreachable");
    return 0;
}
""")
        call = b"\x11\x5a\xa8" + labels["fatal"].to_bytes(2, "big")
        self.assertEqual(image.count(call), 1)
        site = 0x4000 + image.index(call, labels["F_crash"] - 0x4000) + len(call)
        out = self.session("boom normal\nhellowrd\nboom data\nhellowrd\nexit\n")
        self.assertNotIn("stale", out)
        self.assertNotIn("unreachable", out)
        for mapping in ("0123", "0143"):
            self.assertRegex(out, rf"ports {mapping} queued 05\s+fatal error 5A at {site:04X}"
                                  r"\s+A>hellowrd\s+Hello world!\s+10\s+A>")

    def test_service_fatal_twice(self):
        kernel = symbols(BDOS / "bdos.map")
        target = kernel["F_bdio_random"]
        self.assertLess(target, 0x4000)
        # Patch the kernel through slot 2 with mov a, 0x6b / cal :fatal.
        self.install("service", f"""
byte main()
{{
    high(0x73);
    poke16({0x8000 + target}, 0x116b);
    poke8({0x8002 + target}, 0xa8);
    poke16({0x8003 + target}, {kernel["fatal"]});
    high(0x23);
    bdio_call(0x1a, 5, 0);
    putsnl("unreachable");
    return 0;
}}
""")
        out = self.session("service\nhellowrd\n" * 2 + "exit\n")
        self.assertNotIn("unreachable", out)
        self.assertEqual(2, len(re.findall(
            rf"A>service[.\s]+fatal error 6B at {target + 5:04X}\s+"
            r"A>hellowrd\s+Hello world!\s+10", out)))
        self.assertIn("A>exit", out)

    def test_fatal_without_program_halts_in_bcos(self):
        self.install("halt", """
byte main()
{
    poke16(BDIO_VAR_FATAL_SP, 0);
    if(peek8(BDIO_CMDPROMPTADDR + 5) = '7') { low(0x71); }
    printf("ports %w%n", ports());
    asm 0x11, 0x5a, 0xa8, :fatal;
    putsnl("unreachable");
    return 0;
}
""")
        for bank in (0, 7):
            with self.subTest(bank=bank):
                out = self.session(f"halt {bank}\nhellowrd\nexit\n")
                self.assertRegex(out, rf"ports {bank}123\s+fatal error 5A at [0-9A-F]{{4}}\Z")
                self.assertNotIn("A>hellowrd", out)

    def test_eject_and_boot_from_monitor(self):
        boot = self.rom["os_boot"]
        out = self.session(f"bcos\nd 0034 0002\ne {boot:04x}\nhellowrd\nexit\n")
        self.assert_restored(out)
        self.assertRegex(out, rf"> e {boot:04x}\s*booting from FDD")
        self.assertRegex(out, r"A>hellowrd\s+Hello world!\s+10\s+A>exit")

    def assert_restored(self, out):
        fatal = self.rom["fatal"]
        self.assertIn("A>bcos", out)
        self.assertIn("type h for help", out)
        self.assertIn("> d 0034 0002", out)
        self.assertIn(f"0034 {fatal >> 8:02X} {fatal & 255:02X}", out)

    def test_reboot_while_escape_installed(self):
        self.install("reboot", f"""
byte main()
{{
    printf("escape %w%n", #(BDIO_BCOS_FATALSLOT));
    jump({self.rom["os_boot"]});
    return 0;
}}
""")
        out = self.session("reboot\nhellowrd\nbcos\nd 0034 0002\nq\n")
        self.assertRegex(out, r"escape FEBF\s+booting from FDD")
        self.assertRegex(out, r"A>hellowrd\s+Hello world!\s+10\s+A>bcos")
        self.assert_restored(out)

    def test_longest_command_words(self):
        names = ["x" * 44, "b:" + "y" * 42]
        out = self.session("\n".join(names) + "\nhellowrd\n" + ROUND_TRIP + "exit\n",
                           inspect=self.check_copies)
        for name in names:
            self.assertRegex(out, f"A>{name}" + r"\s+error: E0 file not found")
        self.assertRegex(out, r"A>hellowrd\s+Hello world!\s+10\s+A>cp")

    def test_missing_version_slot_refused(self):
        image = bytearray(h.read_bytes(h.ROM))
        image[0x74:0x76] = bytes(2)
        old = self.folder / "old.b81"
        old.write_bytes(image)
        out = self.session("exit\n", rom=old)
        self.assertIn("bDOS needs bcOS 1.3 or newer, this ROM is older", out)
        self.assertNotIn("bDOS 1.5 shell", out)
        self.assertNotIn("A>", out)

    def test_rom_write_protection(self):
        # The harness has no option for --protect-rom. Use only temp copies.
        keys = self.folder / "keys.txt"
        keys.write_bytes(b"ls -a\nhellowrd\nexit\n")
        output = self.folder / "out.txt"
        result = subprocess.run(
            [sys.executable, h.BC64_PY, h.ROM, *h.machine_args(), "--protect-rom", "stop",
             "--disk-a", self.disk, "--disk-b", shutil.copyfile(DISK, self.folder / "b.bdd"),
             "--input", keys, "--output", output, "--max-instructions", "10000000"],
            cwd=self.folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(b"", result.stderr)
        h.assert_markers(output.read_bytes(), [b"BDOS    .SYS", b"Hello world!", b"A>exit", b"bye!"])


if __name__ == "__main__":
    unittest.main()
