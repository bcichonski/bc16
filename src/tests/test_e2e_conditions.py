"""E2E (#213): conditions branch on the compare flags directly. One program, built flat and with
`bc --obj` + blink, runs from the shell and checks, for each of the six comparisons with register and
immediate operands (also with the constant on the left) and a set of boundary values, that `if`,
`if`/`else`, `while`, `!`, `!!`, top-level `&&`/`||` and `!(.. && ..)` take the same branch as the truth
of the comparison, and that its value in an assignment is 0/1 (= > >=) or 0/0x00ff (!= < <=). The
expected output is computed here."""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

BC = os.path.join(h.SRC, "bc", "bc.py")
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
BLINK = os.path.join(h.SRC, "blink.py")
FTOOL = os.path.join(h.SRC, "ftool.py")
BDOS_DIR = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
SCENARIO = "conditions_run"
MAX_INSTRUCTIONS = 300000000

OPS = [("=", "eq", lambda a, b: a == b), ("!=", "ne", lambda a, b: a != b),
       ("<", "lt", lambda a, b: a < b), ("<=", "le", lambda a, b: a <= b),
       (">", "gt", lambda a, b: a > b), (">=", "ge", lambda a, b: a >= b)]
# the value of a comparison in an assignment: 1 for = > >=, 0x00ff for != < <=
VALUE = {"eq": 1, "gt": 1, "ge": 1, "ne": 0xFF, "lt": 0xFF, "le": 0xFF}
# the values the operands take: the edges of every constant below (k - 1, k, k + 1), high byte changes
VALUES = [0x0000, 0x0001, 0x0002, 0x00FE, 0x00FF, 0x0100, 0x0101, 0x1234, 0x8000, 0xFFFD, 0xFFFE, 0xFFFF]
CONST_RIGHT = [0x0000, 0x0001, 0x00FF, 0xFFFE, 0xFFFF]
CONST_LEFT = [0x0000, 0x00FF, 0xFFFF]
# a second comparison for && and ||; its flags are independent of the first
SECOND = (lambda a: a >= 0x0100, "x >= 0x0100")
# falsifying operand pair of the register form, so that a while loop runs exactly once
FALSIFY = {"eq": (1, 0), "ne": (0, 0), "lt": (1, 0), "le": (1, 0), "gt": (0, 1), "ge": (0, 1)}


def hexw(value):
    return "0x%04x" % value


def function_source(name, params, cond, falsify):
    """One function: every condition form on `cond` (a text over x and y, loaded at runtime). Returns
    the flags of the taken branches: 0x01 if, 0x02/0x04 if/else true/false, 0x08 !, 0x10 !!, 0x20 &&,
    0x40 ||, 0x80 !(&&); the loop count in bits 8-9; the class of the value in bits 12-14."""
    second = SECOND[1]
    lines = ["word %s(%s)" % (name, ", ".join("word " + p for p in params)), "{",
             "    word x;", "    word y;", "    word r;", "    word v;", "    word n;",
             "    x <- a;", "    y <- %s;" % ("b" if "b" in params else "a"), "    r <- 0;",
             "    v <- %s;" % cond,
             "    if(v = 1) { r <- r | 0x1000; }",
             "    if(v = 0x00ff) { r <- r | 0x2000; }",
             "    if(v > 1) { if(v != 0x00ff) { r <- r | 0x4000; } }",
             "    if(%s) { r <- r | 0x01; }" % cond,
             "    if(%s) { r <- r | 0x02; } else { r <- r | 0x04; }" % cond,
             "    if(!(%s)) { r <- r | 0x08; }" % cond,
             "    if(!!(%s)) { r <- r | 0x10; }" % cond,
             "    if((%s) && (%s)) { r <- r | 0x20; }" % (cond, second),
             "    if((%s) || (%s)) { r <- r | 0x40; }" % (cond, second),
             "    if(!((%s) && (%s))) { r <- r | 0x80; }" % (cond, second),
             "    n <- 0;"]
    if falsify is not None:
        lines += ["    while(%s) { n <- n + 1; %s }" % (cond, falsify),
                  "    r <- r | (n << 8);"]
    lines += ["    return r;", "}", ""]
    return "\n".join(lines)


def expected_word(op, name, truth, second, loop_ok=True, raw=None):
    """The flags of function_source for a comparison of truth value `truth`."""
    word = 0
    if truth:
        word |= 0x01 | 0x02 | 0x10
        value = VALUE[name] if raw is None else raw
        word |= 0x1000 if value == 1 else 0x2000 if value == 0xFF else 0x4000
    else:
        word |= 0x04 | 0x08
    if truth and second:
        word |= 0x20
    if truth or second:
        word |= 0x40
    if not (truth and second):
        word |= 0x80
    if truth and loop_ok:
        word |= 0x100
    return word


def build_program(ops):
    # `x != 0` and `x > 0` are compiled as the truth test of x: in an assignment they
    # leave x itself, which is non-zero exactly when the comparison is true
    truth_tests = {("ne", "ik", 0), ("gt", "ik", 0)}
    funcs = []
    main = []
    expected = []   # (label, expected line) in output order
    for sym, name, fn in ops:
        # register form: rows by x, columns by y
        funcs.append(function_source("rg_" + name, ["a", "b"], "x %s y" % sym,
                                     "x <- %d; y <- %d;" % FALSIFY[name]))
        main.append("    i <- 0;\n    while(i < 12)\n    {\n        j <- 0;\n        while(j < 12)\n        {\n"
                    "            putw(rg_%s(val(i), val(j)));\n            j <- j + 1;\n        }\n"
                    "        putnl();\n        i <- i + 1;\n    }" % name)
        for a in VALUES:
            expected.append(("reg %s x=%s" % (sym, hexw(a)), "".join(
                "%04X" % expected_word(sym, name, fn(a, b), SECOND[0](a)) for b in VALUES)))
        for side, ks in (("ik", CONST_RIGHT), ("kl", CONST_LEFT)):
            for k in ks:
                cond = "x %s %s" % (sym, hexw(k)) if side == "ik" else "%s %s x" % (hexw(k), sym)
                truth = (lambda a, k=k, side=side, fn=fn: fn(a, k) if side == "ik" else fn(k, a))
                falsifier = None
                for cand in range(0x10000):
                    if not truth(cand):
                        falsifier = "x <- %s;" % hexw(cand)
                        break
                fname = "%s_%s_%04x" % (side, name, k)
                funcs.append(function_source(fname, ["a"], cond, falsifier))
                main.append("    i <- 0;\n    while(i < 12)\n    {\n        putw(%s(val(i)));\n"
                            "        i <- i + 1;\n    }\n    putnl();" % fname)
                expected.append(("%s %s k=%s" % (side, sym, hexw(k)), "".join(
                    "%04X" % expected_word(sym, name, truth(a), SECOND[0](a), falsifier is not None,
                                  a if (name, side, k) in truth_tests else None)
                    for a in VALUES)))
    val = ["word val(word i)", "{"]
    for index, value in enumerate(VALUES[:-1]):
        val.append("    if(i = %d) { return %s; }" % (index, hexw(value)))
    val += ["    return 0xffff;", "}", ""]
    program = "\n".join(["#code 0x6000", "#heap 0xc000", "", "#include std.b", "#include bdosh.b",
                         "#include stdio.b", "", "\n".join(val)] + funcs +
                        ["byte main()", "{", "    word i;", "    word j;"] + main +
                        ['    putsnl("done");', "    return 0;", "}", ""])
    return program, expected


# the code of all six comparisons does not fit one program: one program per pair of operators
GROUPS = [OPS[0:2], OPS[2:4], OPS[4:6]]


class ConditionTests(unittest.TestCase):
    program = ""

    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build_flat(self, folder):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.b")) + glob.glob(os.path.join(BDOS_DIR, "*.h")):
            shutil.copy(lib, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(self.program)
        self.run_tool(folder, BC, "--btap", "prog.b")
        self.run_tool(folder, ASMC, "--btap", "prog.basm")
        self.run_tool(folder, FTOOL, "btap2bin", "prog.btap", "prog.sectors")
        with open(os.path.join(folder, "prog.sectors"), "rb") as handle:
            return handle.read()

    def build_obj(self, folder):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(self.program)
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder)
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            return handle.read()

    def result_lines(self, out, command):
        section = re.search(rb"A>" + command + rb"[^\n]*\n(.*?)(?=A>)", out, re.S)
        self.assertIsNotNone(section, "no output of %s:\n%s" % (command, out.decode("latin-1")[-1500:]))
        lines = [l.strip().upper() for l in section.group(1).decode("latin-1").split("\n") if l.strip()]
        return [l for l in lines if re.fullmatch(r"[0-9A-F]+", l)]

    def check_group(self, ops):
        self.program, expected = build_program(ops)
        with tempfile.TemporaryDirectory() as tmp:
            flat_dir = os.path.join(tmp, "flat")
            obj_dir = os.path.join(tmp, "obj")
            os.mkdir(flat_dir)
            os.mkdir(obj_dir)
            flat = self.build_flat(flat_dir)
            obj = self.build_obj(obj_dir)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EFLAT.PRG", flat)
            h.disc_put(disk, "E2EOBJ.PRG", obj)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eflat\ne2eobj\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk},
                                max_instructions=MAX_INSTRUCTIONS)
        h.assert_markers(out, [b"A>e2eflat", b"done", b"A>e2eobj", b"done"])
        for command in (b"e2eflat", b"e2eobj"):
            lines = self.result_lines(out, command)
            self.assertEqual(len(lines), len(expected), command)
            for (label, want), got in zip(expected, lines):
                self.assertEqual(got, want, "%s: %s" % (command.decode(), label))

    def test_conditions_eq_ne(self):
        self.check_group(GROUPS[0])

    def test_conditions_lt_le(self):
        self.check_group(GROUPS[1])

    def test_conditions_gt_ge(self):
        self.check_group(GROUPS[2])


if __name__ == "__main__":
    unittest.main()
