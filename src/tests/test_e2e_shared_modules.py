"""E2E: the shared B modules RDR, PRE and BOFW of the BC64 toolchain in src/bcc64 (#118, area bcc64).

T1: RDR, the texted / plain line reader.

One session runs a B program that reads fixtures from disc A (and B) through RDR and prints every
line as NAME.EXT:<line>:<text>: TextEd files, plain files with every line end, include pushes up to
3 levels with the pop back, the main file on B with includes on A, and the error cases.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import bof
import ftool_text

BDOS_DIR = os.path.join(h.SRC, "bdos")
BCC64_DIR = os.path.join(h.SRC, "bcc64")
RDR_PROGRAM = os.path.join(h.GOLDEN_DIR, "shared_modules_rdr_prog.b")
RDR_SCENARIO = "shared_modules_rdr_run"
SECTION = re.compile(rb"A>e2eprog[^\n]*\n(.*?)(?=A>)", re.S)
MAX_INSTRUCTIONS = 400000000
ATTR_R = h.ATTR_R

TEXTED_LINES = [b"first line", b"", b"line with <tab>\tand more", b"x" * 80] + \
    [b"line number %d of the texted file" % n for n in range(5, 16)]
INC1_LINES = [b"inc1 a", b"@B:INCB    TXT", b"inc1 c", b"@A:INC2    TXT", b"inc1 e"]
# A CR directly before the sector boundary: the CR is byte 127 of the file, the LF byte 128.
CRLF_LINES = [b"c" * 50, b"d" * 50, b"e" * 23, b"f", b"", b"last without end"]


def texted_raw(records):
    return b"".join(b"%s\x13" % record for record in records)


def plain_fixtures():
    crlf = b"\r\n".join(CRLF_LINES)
    assert crlf[127:129] == b"\r\n"
    return [
        ("SKIPREC.TXT", texted_raw([
            b"10 first", b"abc no number", b"20 second", b"30 ", b" 40 leading space",
            b"123456 six digits", b"65535 highest", b"65536 over", b"50 end"]) + b"\x00" + b"60 junk\x13"),
        ("PLAINLF.TXT", b"one\ntwo\n\nfour\nlast without end"),
        ("PLAINCR.TXT", b"a\rb\r\rd\r"),
        ("PLAIN13.TXT", b"x\x13y\x13\x13z"),
        ("PLAINCRL.TXT", crlf),
        ("PADDED.TXT", b"abc\ndef\n\x00junk after the zero\n"),
        ("EMPTY.TXT", b""),
        ("INC2.TXT", b"inc2 1\ninc2 2\n"),
        ("DEEP1.TXT", b"deep1\n@A:DEEP2   TXT\n"),
        ("DEEP2.TXT", b"deep2\n@A:DEEP3   TXT\n"),
        ("DEEP3.TXT", b"deep3\n@A:DEEP4   TXT\n"),
        ("MISS.TXT", b"miss 1\n@A:NOPE    TXT\nnever\n"),
        ("LONGPL.TXT", b"ok\n" + b"y" * 80 + b"\n" + b"z" * 81 + b"\nnever\n"),
        ("LONGTX.TXT", texted_raw([b"10 ok", b"20 " + b"w" * 81, b"30 never"]) + b"\x00"),
    ]


PRE_PROGRAM = os.path.join(h.GOLDEN_DIR, "shared_modules_pre_prog.b")
PRE_SCENARIO = "shared_modules_pre_run"
PREOBJ_PROGRAM = os.path.join(h.GOLDEN_DIR, "shared_modules_preobj_prog.b")
PREOBJ_SCENARIO = "shared_modules_preobj_run"
LONG_VALUE = b"v" * 59
PRE_MAIN_LINES = [
    b"#define MAX 10", b"x <- MAX + y;", b"#include pincb.txt", b"#include pinca.txt",
    b"#include a:PINCB.TXT", b"MAXLINE + MY_MAX + MAX", b"LOCAL BIG", b"done main"]


def pre_fixtures_a():
    return [
        ("PINCB.TXT", b"pincb from A: MAX\n"),
        ("PINCA.TXT", b"  #define LOCAL 7\nlocal LOCAL MAX\n\t#define BIG BIG\n"),
        ("PRULES.TXT", b"\n".join([
            b"#define MAX 10",
            b"x <- MAX + y;",
            b"MAXLINE + MY_MAX + MAX",
            b'puts("MAX"); MAX',
            b"c <- '\"'; d <- MAX; e <- '/'; f <- MAX;",
            b"#define M 10",
            b"c <- 'M'; M",
            b"x <- MAX; // MAX stays",
            b'puts("//"); MAX',
            b"#define x10 5",
            b"#define xFF 6",
            b"y <- 0x10 + 0xFF; x10",
            b"#define AB 9",
            b"a <- 0xAB; AB",
            b"#define EXPR (1 + 2)",
            b"x <- EXPR * 3;",
            b"#define A B",
            b"#define B 1",
            b"A",
            b'asm "mov ci, MAX ; MAXX";',
            b"#define V 1",
            b"#define V 2",
            b"V",
            b"#define V 2",
            b"V",
            b"#define   SP    a b   ",
            b"[SP]",
            b"#define\tTB\t3\t",
            b"TB TB",
            b"#foo MAX",
            b"#defineX MAX",
            b"  # define MAX",
            b"  #link   runtime  ",
            b"#code 0x6000",
            b"#heap a000",
            b"#codelimit 0X5D00",
            b"#code ffff",
            b"\t#heap 0x0000012",
            b'"unterminated MAX',
            b"",
            b"last MAX"]) + b"\n"),
        ("PTABLE.TXT", b"#define AAAA 1111\n#define AAAA 2222\nAAAA\n#define BB 1\nBB AAAA\n#define C 1\nnever\n"),
        ("PLONG.TXT", b"#define L " + LONG_VALUE + b"\nL  L\nL   L\nnever\n"),
        ("EDEF1.TXT", b"#define\nnever\n"),
        ("EDEF2.TXT", b"ok\n#define ONLY \nnever\n"),
        ("EDEF3.TXT", b"#define 1BAD 2\nnever\n"),
        ("EDEF4.TXT", b"#define A-B 2\nnever\n"),
        ("ELINK1.TXT", b"#link\nnever\n"),
        ("ELINK2.TXT", b"#link a b\nnever\n"),
        ("ELINK3.TXT", b"#link 9x\nnever\n"),
        ("EADDR1.TXT", b"#code 0x\nnever\n"),
        ("EADDR2.TXT", b"#heap 10000\nnever\n"),
        ("EADDR3.TXT", b"#codelimit 5d00 x\nnever\n"),
        ("EINC1.TXT", b"#include nofile.txt\nnever\n"),
        ("EINC3.TXT", b"#include toolongname.txt\nnever\n"),
    ]


BOFW_PROGRAM = os.path.join(h.GOLDEN_DIR, "shared_modules_bofw_prog.b")
BOFW_SCENARIO = "shared_modules_bofw_run"
BOFW_DUMP_TOOL = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")


def bofw_unit(length, seed):
    return bytes((seed + i * 7) & 0xFF for i in range(length))


def bofw_oracle():
    """The calls of shared_modules_bofw_prog.b (writeout) driven through the host BofWriter (D-7)."""
    w = bof.BofWriter("demo")
    k0 = w.extrn("alpha")
    k1 = w.extrn("beta")
    assert (k0, k1) == (0, 1)
    w.need("runtime")
    w.addr(bof.ADDR_CODE, 0x6000)
    w.addr(bof.ADDR_HEAP, 0xA000)
    w.addr(bof.ADDR_CODELIMIT, 0x5D00)
    w.sectabs(0x6000, "text")
    w.sectstat("data")
    w.globl("main")
    w.abs_symbol(0x1234, "CONST")
    w.label(1)
    w.code(bofw_unit(100, 1), [(bof.FIX_HI8, 5, 0x1234), (bof.FIX_ABS16, 20), (bof.FIX_REL15, 30),
                               (bof.FIX_LO8, 7, 0x00AB), (bof.FIX_HILO, 50, 0xBEEF),
                               (bof.FIX_REL7, 90, 0x0102), (bof.FIX_HI8, 2, 0x0001)])
    w.code(bofw_unit(100, 2), [(bof.FIX_HI8, 3, 9), (bof.FIX_HI8, 1, 0x8001), (bof.FIX_ABS16, 0),
                               (bof.FIX_HI8, 3, 5)])
    w.code(bofw_unit(60, 3), [(bof.FIX_ABS16, 0), (bof.FIX_ABS16, 58)])
    w.label(2)
    w.code(bofw_unit(55, 5))
    fixes = [(bof.FIX_HI8, 2, 7), (bof.FIX_HI8, 1, 4), (bof.FIX_HI8, 0, 1)]
    fixes += [(bof.FIX_HI8, i, i * 3 + 1) for i in range(3, 100)]
    fixes += [(bof.FIX_HILO, 150, 0x0A0B), (bof.FIX_LO8, 199, 7), (bof.FIX_REL7, 10, 5), (bof.FIX_REL15, 100)]
    w.code(bofw_unit(200, 6), fixes)
    w.code(bofw_unit(255, 7), [(bof.FIX_ABS16, (i * 37) % 250) for i in range(20)])
    w.code(bofw_unit(4, 8), [(bof.FIX_HILO, 1, 0x4242)])
    w.code(b"")
    assert w.extrn("gamma") == 2
    w.code(bofw_unit(10, 9))
    w.need("late")
    w.code(bofw_unit(10, 10))
    w.addr(bof.ADDR_HEAP, 0x1111)
    w.code(bofw_unit(10, 11))
    w.sectstat("bss")
    w.code(bofw_unit(10, 12))
    w.sectabs(0x7000, "late")
    w.code(bofw_unit(10, 13))
    w.globl("tail")
    w.code(bofw_unit(10, 14))
    w.abs_symbol(5, "FIVE")
    w.code(bofw_unit(10, 15))
    w.end()
    return w.getvalue()


AC1_PROGRAM = os.path.join(h.GOLDEN_DIR, "shared_modules_ac1_prog.b")
AC1_SCENARIO = "shared_modules_ac1_run"
AC1_MAIN = [b"#define NAME alpha", b"#link runtime", b"#code 0x6000", b"first NAME line",
            b"#include plain.txt", b"#heap a000", b"last NAME ONLYA"]
AC1_PLAIN = b"#define COLOR red\nplain COLOR NAME\n#include deep.txt\n#codelimit 5d00\nback COLOR\n"
AC1_DEEP = b"deep NAME COLOR\n#define ONLYA 77\ntail ONLYA\n"
# the expansion computed by hand: ("line", file, number, text), ("need", name), ("addr", kind, value)
AC1_EXPECTED = [
    ("need", b"runtime"), ("addr", bof.ADDR_CODE, 0x6000),
    ("line", b"MAIN.TXT", 40, b"first alpha line"),
    ("line", b"PLAIN.TXT", 2, b"plain red alpha"),
    ("line", b"DEEP.TXT", 1, b"deep alpha red"),
    ("line", b"DEEP.TXT", 3, b"tail 77"),
    ("addr", bof.ADDR_CODELIMIT, 0x5D00),
    ("line", b"PLAIN.TXT", 5, b"back red"),
    ("addr", bof.ADDR_HEAP, 0xA000),
    ("line", b"MAIN.TXT", 70, b"last alpha 77"),
]


def ac1_oracle():
    w = bof.BofWriter("ac1")
    w.extrn("ext1")
    w.sectstat("data")
    w.globl("main")
    w.label(1)
    for item in AC1_EXPECTED:
        if item[0] == "need":
            w.need(item[1].decode())
        elif item[0] == "addr":
            w.addr(item[1], item[2])
        else:
            w.code(item[3], [(bof.FIX_ABS16, 0), (bof.FIX_HI8, 2, item[2])])
    w.end()
    return w.getvalue()


def ac1_printed():
    out = []
    for item in AC1_EXPECTED:
        if item[0] == "need":
            out.append(b"MAIN.TXT:20:link " + item[1])
        elif item[0] == "addr":
            where = {0: b"MAIN.TXT:30:", 2: b"PLAIN.TXT:4:", 1: b"MAIN.TXT:60:"}[item[1]]
            out.append(where + b"addr %d %04X" % (item[1], item[2]))
        else:
            out.append(b"%s:%d:%s" % (item[1], item[2], item[3]))
    return out


class SharedModulesTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build_program(self, tmp, program, disk_a):
        for folder in (BDOS_DIR, BCC64_DIR):
            for lib in glob.glob(os.path.join(folder, "*.b")) + glob.glob(os.path.join(folder, "*.h")):
                shutil.copy(lib, tmp)
        for module in glob.glob(os.path.join(BCC64_DIR, "*a.basm")):
            shutil.copy(module, tmp)
        shutil.copy(program, os.path.join(tmp, "prog.b"))
        self.run_tool(tmp, os.path.join(h.SRC, "bc", "bc.py"), "--btap", "prog.b")
        self.run_tool(tmp, os.path.join(h.SRC, "bc81asmc", "bc81asmc.py"), "--btap", "prog.basm")
        self.run_tool(tmp, os.path.join(h.SRC, "ftool.py"), "btap2bin", "prog.btap", "prog.sectors")
        with open(os.path.join(tmp, "prog.sectors"), "rb") as handle:
            h.disc_put(disk_a, "E2EPROG.PRG", handle.read())

    def put_texted(self, tmp, disk, name, lines):
        host = os.path.join(tmp, "host_" + name)
        with open(host, "wb") as handle:
            handle.write(b"".join(line + b"\n" for line in lines))
        ftool_text.import_text(disk, host, name)

    def test_rdr_texted_plain_and_includes(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            shutil.copyfile(h.UTILS_DISK, disk_b)
            self.build_program(tmp, RDR_PROGRAM, disk_a)
            self.put_texted(tmp, disk_a, "TEXTED.TXT", TEXTED_LINES)
            self.put_texted(tmp, disk_a, "INC1.TXT", INC1_LINES)
            for name, data in plain_fixtures():
                h.disc_put(disk_a, name, data, ATTR_R)
            h.disc_put(disk_b, "MAINB.TXT", b"main 1\n@A:INC1    TXT\nmain 3\n", ATTR_R)
            h.disc_put(disk_b, "INCB.TXT", b"incb 1\r\nincb 2\r\n", ATTR_R)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(RDR_SCENARIO, session, disks={"a": disk_a, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS)
        match = SECTION.search(out)
        self.assertIsNotNone(match, "no program output between A>e2eprog and the next prompt:\n%s"
                             % out.decode("latin-1")[-1500:])
        body = match.group(1)
        h.assert_markers(body, [
            # texted: record numbers, a blank line is one space, text of 80 characters passes
            b"TEXTED.TXT:10:first line", b"TEXTED.TXT:30:line with <tab>\tand more",
            b"TEXTED.TXT:40:" + b"x" * 80, b"TEXTED.TXT:150:line number 15 of the texted file",
            # skipped records, the 0x00 end hides what follows
            b"SKIPREC.TXT:10:first", b"SKIPREC.TXT:20:second", b"SKIPREC.TXT:65535:highest",
            b"SKIPREC.TXT:50:end",
            # plain line ends
            b"PLAINLF.TXT:3:", b"PLAINLF.TXT:5:last without end",
            b"PLAINCR.TXT:3:", b"PLAINCR.TXT:4:d", b"PLAIN13.TXT:3:", b"PLAIN13.TXT:4:z",
            b"PLAINCRL.TXT:3:" + b"e" * 23, b"PLAINCRL.TXT:4:f", b"PLAINCRL.TXT:6:last without end",
            b"PADDED.TXT:2:def",
            # includes: main on B, includes on A, three levels, pop back to the line after the include
            b"MAINB.TXT:2:@A:INC1    TXT", b"INC1.TXT:10:inc1 a", b"INCB.TXT:2:incb 2",
            b"INC1.TXT:30:inc1 c", b"INC2.TXT:2:inc2 2", b"INC1.TXT:50:inc1 e", b"MAINB.TXT:3:main 3",
            # errors
            b"DEEP3.TXT:2: error: include nested too deep",
            b"MISS.TXT:2: error: file not found: NOPE.TXT",
            b"NOMAIN.TXT:0: error: file not found",
            b"LONGPL.TXT:3: error: line too long", b"LONGTX.TXT:20: error: line too long",
            b"done"])
        for bad in (b"drive changed", b"depth bad", b"SKIPREC.TXT:60", b"PADDED.TXT:3", b"LONGPL.TXT:4",
                    b"LONGTX.TXT:30", b"MISS.TXT:3", b"DEEP4.TXT"):
            self.assertNotIn(bad, body)
        h.check_golden(h.golden_path(RDR_SCENARIO), body, scenario=RDR_SCENARIO)

    def test_pre_directives_defines_and_includes(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            shutil.copyfile(h.UTILS_DISK, disk_b)
            self.build_program(tmp, PRE_PROGRAM, disk_a)
            self.put_texted(tmp, disk_b, "PMAIN.TXT", PRE_MAIN_LINES)
            for name, data in pre_fixtures_a():
                h.disc_put(disk_a, name, data, ATTR_R)
            h.disc_put(disk_b, "PINCB.TXT", b"pincb from B: MAX\n", ATTR_R)
            h.disc_put(disk_b, "EINC2.TXT", b"#include b:pinca.txt\nnever\n", ATTR_R)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(PRE_SCENARIO, session, disks={"a": disk_a, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS)
        match = SECTION.search(out)
        self.assertIsNotNone(match, "no program output between A>e2eprog and the next prompt:\n%s"
                             % out.decode("latin-1")[-1500:])
        body = match.group(1)
        h.assert_markers(body, [
            # include lookup: main on B; a bare name on the main drive first, then on A; an explicit A: prefix
            b"PMAIN.TXT:20:x <- 10 + y;", b"PINCB.TXT:1:pincb from B: 10", b"PINCA.TXT:2:local 7 10",
            b"PINCB.TXT:1:pincb from A: 10", b"PMAIN.TXT:60:MAXLINE + MY_MAX + 10", b"PMAIN.TXT:70:7 BIG",
            b"PMAIN.TXT:80:done main",
            # the #19 rule cases of bc_define_tests
            b"PRULES.TXT:2:x <- 10 + y;", b"PRULES.TXT:3:MAXLINE + MY_MAX + 10",
            b'PRULES.TXT:4:puts("MAX"); 10',
            b"PRULES.TXT:5:c <- '\"'; d <- 10; e <- '/'; f <- 10;",
            b"PRULES.TXT:7:c <- 'M'; 10", b"PRULES.TXT:8:x <- 10; // MAX stays",
            b'PRULES.TXT:9:puts("//"); 10', b"PRULES.TXT:12:y <- 0x10 + 0xFF; 5",
            b"PRULES.TXT:14:a <- 0xAB; 9", b"PRULES.TXT:16:x <- (1 + 2) * 3;", b"PRULES.TXT:19:B",
            # no asm-string exception (D-4)
            b'PRULES.TXT:20:asm "mov ci, MAX ; MAXX";',
            # redefinition: warning, the new value wins; the same value again is silent
            b"PRULES.TXT:22: warning: redefined: V", b"PRULES.TXT:23:2", b"PRULES.TXT:25:2",
            b"PRULES.TXT:27:[a b]", b"PRULES.TXT:29:3 3",
            # unknown #words and #word without a blank are lines, expanded
            b"PRULES.TXT:30:#foo 10", b"PRULES.TXT:31:#defineX 10", b"PRULES.TXT:32:  # define 10",
            # events
            b"PRULES.TXT:33:link runtime", b"PRULES.TXT:34:addr 0 6000", b"PRULES.TXT:35:addr 1 A000",
            b"PRULES.TXT:36:addr 2 5D00", b"PRULES.TXT:37:addr 0 FFFF", b"PRULES.TXT:38:addr 1 0012",
            b'PRULES.TXT:39:"unterminated MAX', b"PRULES.TXT:40:", b"PRULES.TXT:41:last 10",
            # a full table (after a redefinition freed its old entry)
            b"PTABLE.TXT:2: warning: redefined: AAAA", b"PTABLE.TXT:3:2222", b"PTABLE.TXT:5:1 2222",
            b"PTABLE.TXT:6: error: define table full",
            # expanded line length
            b"PLONG.TXT:2:" + LONG_VALUE + b"  " + LONG_VALUE,
            b"PLONG.TXT:3: error: expanded line too long",
            # malformed directives
            b"EDEF1.TXT:1: error: malformed #define", b"EDEF2.TXT:2: error: malformed #define",
            b"EDEF3.TXT:1: error: malformed #define", b"EDEF4.TXT:1: error: malformed #define",
            b"ELINK1.TXT:1: error: malformed #link", b"ELINK2.TXT:1: error: malformed #link",
            b"ELINK3.TXT:1: error: malformed #link", b"EADDR1.TXT:1: error: malformed #code",
            b"EADDR2.TXT:1: error: malformed #heap", b"EADDR3.TXT:1: error: malformed #codelimit",
            # include errors
            b"EINC1.TXT:1: error: file not found: NOFILE.TXT", b"EINC2.TXT:1: error: file not found: PINCA.TXT",
            b"EINC3.TXT:1: error: malformed #include",
            b"done"])
        for bad in (b"drive changed", b"depth bad", b"never", b"PRULES.TXT:1:", b"PRULES.TXT:21:",
                    b"PRULES.TXT:24:", b"PRULES.TXT:26:", b"PRULES.TXT:28:", b"PTABLE.TXT:1:", b"PMAIN.TXT:30:"):
            self.assertNotIn(bad, body)
        self.assertEqual(1, body.count(b"redefined: V"))
        self.assertEqual(sorted(set(re.findall(rb"malformed #[^\r\n]*", body))),
                         [b"malformed #code", b"malformed #codelimit", b"malformed #define", b"malformed #heap",
                          b"malformed #include", b"malformed #link"])
        h.check_golden(h.golden_path(PRE_SCENARIO), body, scenario=PRE_SCENARIO)

    def test_pre_object_mode_include_reports_link_then_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            self.build_program(tmp, PREOBJ_PROGRAM, disk_a)
            fixtures = [
                ("OMAIN.TXT", b"#include stdx.b\nafter stdx\n#include a:Util.B\n#include oplain.txt\nend main\n"),
                ("OERR.TXT", b"first\n#include nohdr.b\nnever\n"),
                ("STDX.H", b"stdx header 1\nstdx header 2\n"),
                ("UTIL.H", b"util header\n"),
                ("OPLAIN.TXT", b"plain include\n"),
            ]
            for name, data in fixtures:
                h.disc_put(disk_a, name, data, ATTR_R)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(PREOBJ_SCENARIO, session, disks={"a": disk_a},
                                max_instructions=MAX_INSTRUCTIONS)
        match = SECTION.search(out)
        self.assertIsNotNone(match, "no program output between A>e2eprog and the next prompt:\n%s"
                             % out.decode("latin-1")[-1500:])
        body = match.group(1)
        h.assert_markers(body, [
            # on: the LINK (stem as spelled, no drive prefix) at the include line, then the header's lines
            b"OMAIN.TXT:1:link stdx", b"STDX.H:1:stdx header 1", b"STDX.H:2:stdx header 2",
            b"OMAIN.TXT:2:after stdx", b"OMAIN.TXT:3:link Util", b"UTIL.H:1:util header",
            # a non-.b include is unchanged
            b"OPLAIN.TXT:1:plain include", b"OMAIN.TXT:5:end main",
            # a missing header: the include line, the header's name
            b"OERR.TXT:1:first", b"OERR.TXT:2: error: file not found: NOHDR.H",
            # off: the .b file is read as given
            b"OMAIN.TXT:1: error: file not found: STDX.B",
            b"done"])
        for bad in (b"drive changed", b"depth bad", b"never", b"link nohdr"):
            self.assertNotIn(bad, body)
        h.check_golden(h.golden_path(PREOBJ_SCENARIO), body, scenario=PREOBJ_SCENARIO)

    def dump_object(self, tmp, name, data):
        path = os.path.join(tmp, name)
        with open(path, "wb") as handle:
            handle.write(data)
        result = subprocess.run([sys.executable, BOFW_DUMP_TOOL, "--dump", path], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=120)
        self.assertEqual(0, result.returncode, "--dump of %s failed:\n%s" % (name, result.stderr.decode()))
        return result.stdout

    def test_bofw_records_flush_rules_and_disc_full(self):
        expected = bofw_oracle()
        # every record kind and every flush rule is really in the oracle
        tags = {record.tag for record in bof.read_records(expected)}
        self.assertEqual(set(bof.RECORD_NAMES), tags)
        code_sizes = [len(record.content) for record in bof.read_records(expected) if record.tag == bof.TAG_CODE]
        self.assertIn(255, code_sizes)
        f8_sizes = [len(record.content) for record in bof.read_records(expected) if record.tag == bof.TAG_HI8]
        self.assertIn(255, f8_sizes)
        sectors = -(-len(expected) // h.SECTOR_SIZE)
        got = {}

        def inspect(paths):
            for name in ("OUT.O", "ERR1.O", "FULL.O"):
                got[name] = h.read_file(paths["a"], name)[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            self.build_program(tmp, BOFW_PROGRAM, disk_a)
            # leave OUT.O, the header sector of ERR1.O and a single free sector for FULL.O
            used = max(e.track * h.SECTORS_PER_TRACK + e.sector + e.length for e in h.read_catalog(disk_a))
            free = h.TRACKS * h.SECTORS_PER_TRACK - used - sectors - 1 - 1
            self.assertGreater(free, 0)
            index = 0
            while free > 0:
                count = min(free, 255)
                h.disc_put(disk_a, "FILL%d.DAT" % index, bytes(count * h.SECTOR_SIZE), ATTR_R)
                free -= count
                index += 1
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(BOFW_SCENARIO, session, disks={"a": disk_a}, inspect=inspect,
                                max_instructions=MAX_INSTRUCTIONS)
            match = SECTION.search(out)
            self.assertIsNotNone(match, "no program output:\n%s" % out.decode("latin-1")[-1500:])
            body = match.group(1)
            h.assert_markers(body, [b"k=0 1", b"k=2", b"out end=0", b"long unit=3",
                                    b"ERR1.O:0: error: code unit too long", b"extrn=65535", b"err end=3",
                                    b"full open=0", b"FULL.O:0: error: disc full", b"full end=3", b"done"])
            self.assertEqual(1, body.count(b"code unit too long"))
            self.assertEqual(1, body.count(b"disc full"))
            data = got["OUT.O"]
            self.assertEqual(expected, data[:len(expected)])
            self.assertEqual(sectors * h.SECTOR_SIZE, len(data))
            self.assertEqual(bytes(len(data) - len(expected)), data[len(expected):])
            # the dump of the file exactly as read (padding included) is the dump of the oracle bytes
            self.assertEqual(self.dump_object(tmp, "oracle.o", expected), self.dump_object(tmp, "disc.o", data))
            # after the error only the header is in the file (no END), padded with zeros
            self.assertEqual(b"\xb0\x04\x01err" + bytes(h.SECTOR_SIZE - 6), got["ERR1.O"])
        h.check_golden(h.golden_path(BOFW_SCENARIO), body, scenario=BOFW_SCENARIO)

    def test_ac1_texted_plain_includes_defines_to_object_file(self):
        expected = ac1_oracle()
        got = {}

        def inspect(paths):
            got["TEST.O"] = h.read_file(paths["b"], "TEST.O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            shutil.copyfile(h.UTILS_DISK, disk_b)
            self.build_program(tmp, AC1_PROGRAM, disk_a)
            self.put_texted(tmp, disk_b, "MAIN.TXT", AC1_MAIN)
            h.disc_put(disk_b, "PLAIN.TXT", AC1_PLAIN, ATTR_R)
            h.disc_put(disk_a, "DEEP.TXT", AC1_DEEP, ATTR_R)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(AC1_SCENARIO, session, disks={"a": disk_a, "b": disk_b}, inspect=inspect,
                                max_instructions=MAX_INSTRUCTIONS)
            match = SECTION.search(out)
            self.assertIsNotNone(match, "no program output:\n%s" % out.decode("latin-1")[-1500:])
            body = match.group(1)
            h.assert_markers(body, ac1_printed() + [b"-- eof", b"done"])
            for bad in (b"error", b"warning", b"depth bad", b"-- stop"):
                self.assertNotIn(bad, body)
            data = got["TEST.O"]
            self.assertEqual(expected, data[:len(expected)])
            self.assertEqual(-(-len(expected) // h.SECTOR_SIZE) * h.SECTOR_SIZE, len(data))
            self.assertEqual(bytes(len(data) - len(expected)), data[len(expected):])
            # the dump of the file exactly as read (padding included) is the dump of the oracle bytes
            self.assertEqual(self.dump_object(tmp, "oracle.o", expected), self.dump_object(tmp, "disc.o", data))
        h.check_golden(h.golden_path(AC1_SCENARIO), body, scenario=AC1_SCENARIO)


if __name__ == "__main__":
    unittest.main()
