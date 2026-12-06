"""E2E (#18): operator precedence of B 1.5 on the emulated CPU. One program, built with `bc --obj` +
blink, runs from the shell and prints one line per expression (the value for several operand tuples).
Covers each adjacent pair of levels (unary, * / %, + -, << >>, < <= > >=, = !=, &, |, &&, ||) with operands
for which the C parse and the other parse differ, unary scope, left associativity, the 0/1 value of `||` and
`&&` in a return, an assignment and an argument, and unparenthesised conditions in if/while. The expected
values are computed here by the C rules on 16-bit unsigned words. The value of a comparison in a value
context is 1 for = > >= and 0x00ff for != < <= (docs/03-compiler.md), modelled by EQ.. below."""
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
BLINK = os.path.join(h.SRC, "blink.py")
BDOS_DIR = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
SCENARIO = "precedence_run"
MAX_INSTRUCTIONS = 100000000
M = 0xFFFF
MEM = 0xB000      # a word with a known value is stored here by main
MEMVAL = 0x1234


def EQ(x, y): return 1 if x == y else 0
def GT(x, y): return 1 if x > y else 0
def GE(x, y): return 1 if x >= y else 0
def NE(x, y): return 0xFF if x != y else 0
def LT(x, y): return 0xFF if x < y else 0
def LE(x, y): return 0xFF if x <= y else 0
def AND(x, y): return 1 if x and y else 0
def OR(x, y): return 1 if x or y else 0
def NOT(x): return 0 if x else 1
def INV(x): return ~x & M
def DEREF(x): return MEMVAL if x == MEM else 0
def SHL(x, y): return (x << y) & M


# (B text over a b c d, python model, operand tuples)
EXPRESSIONS = [
    # unary vs * / %
    ("~a * b", lambda a, b, c, d: INV(a) * b & M, [(3, 5, 0, 0)]),
    ("!a * b", lambda a, b, c, d: NOT(a) * b & M, [(0, 7, 0, 0)]),
    ("~a / b", lambda a, b, c, d: INV(a) // b, [(0xFF00, 3, 0, 0)]),
    ("~a % b", lambda a, b, c, d: INV(a) % b, [(0x00FF, 0x10, 0, 0)]),
    # * / % vs + -
    ("a + b * c", lambda a, b, c, d: (a + b * c) & M, [(2, 3, 4, 0)]),
    ("a * b + c", lambda a, b, c, d: (a * b + c) & M, [(2, 3, 4, 0)]),
    ("a - b * c", lambda a, b, c, d: (a - b * c) & M, [(20, 3, 4, 0)]),
    ("a + b / c", lambda a, b, c, d: (a + b // c) & M, [(1, 8, 2, 0)]),
    ("a + b % c", lambda a, b, c, d: (a + b % c) & M, [(1, 9, 4, 0)]),
    ("a / b - c", lambda a, b, c, d: (a // b - c) & M, [(20, 2, 3, 0)]),
    # + - vs << >>
    ("a + b << c", lambda a, b, c, d: SHL(a + b, c), [(1, 2, 3, 0)]),
    ("a << b + c", lambda a, b, c, d: SHL(a, b + c), [(1, 2, 3, 0)]),
    ("a << b - c", lambda a, b, c, d: SHL(a, b - c), [(1, 5, 2, 0)]),
    ("a - b >> c", lambda a, b, c, d: ((a - b) & M) >> c, [(20, 4, 2, 0)]),
    ("a >> b + c", lambda a, b, c, d: a >> (b + c), [(0x100, 2, 2, 0)]),
    # << >> vs < <= > >=
    ("a << b > c", lambda a, b, c, d: GT(SHL(a, b), c), [(1, 3, 9, 0), (1, 3, 5, 0)]),
    ("a < b << c", lambda a, b, c, d: LT(a, SHL(b, c)), [(5, 1, 3, 0)]),
    ("a >> b >= c", lambda a, b, c, d: GE(a >> b, c), [(0x40, 2, 0x10, 0), (0x40, 2, 0x11, 0)]),
    ("a <= b >> c", lambda a, b, c, d: LE(a, b >> c), [(3, 0x10, 2, 0), (5, 0x10, 2, 0)]),
    # < <= > >= vs = !=
    ("a < b = c", lambda a, b, c, d: EQ(LT(a, b), c), [(1, 2, 0xFF, 0), (2, 1, 0, 0)]),
    ("a = b < c", lambda a, b, c, d: EQ(a, LT(b, c)), [(0xFF, 1, 2, 0), (0, 2, 1, 0)]),
    ("a > b = c", lambda a, b, c, d: EQ(GT(a, b), c), [(5, 2, 1, 0), (2, 5, 0, 0)]),
    ("a != b >= c", lambda a, b, c, d: NE(a, GE(b, c)), [(1, 5, 2, 0), (0, 5, 9, 0)]),
    # = != vs &
    ("a & b = c", lambda a, b, c, d: a & EQ(b, c), [(3, 7, 7, 0)]),
    ("a = b & c", lambda a, b, c, d: EQ(a, b) & c, [(2, 3, 2, 0)]),
    ("a & b != c", lambda a, b, c, d: a & NE(b, c), [(0xF0, 1, 2, 0)]),
    ("a != b & c", lambda a, b, c, d: NE(a, b) & c, [(1, 2, 0xF, 0)]),
    # & vs |
    ("a | b & c", lambda a, b, c, d: a | (b & c), [(1, 2, 4, 0)]),
    ("a & b | c", lambda a, b, c, d: (a & b) | c, [(1, 2, 4, 0)]),
    # | vs &&
    ("a | b && c", lambda a, b, c, d: AND(a | b, c), [(2, 0, 1, 0)]),
    ("a && b | c", lambda a, b, c, d: AND(a, b | c), [(1, 0, 2, 0)]),
    # && vs ||
    ("a || b && c", lambda a, b, c, d: OR(a, AND(b, c)), [(1, 0, 0, 0), (0, 5, 0, 0), (0, 5, 6, 0)]),
    ("a && b || c", lambda a, b, c, d: OR(AND(a, b), c), [(0, 1, 1, 0), (0, 1, 0, 0), (1, 1, 0, 0)]),
    ("a || b && c || d", lambda a, b, c, d: OR(OR(a, AND(b, c)), d), [(0, 1, 0, 0), (0, 1, 1, 0), (0, 0, 0, 7)]),
    ("a && b || c && d", lambda a, b, c, d: OR(AND(a, b), AND(c, d)), [(1, 0, 0, 0), (1, 0, 1, 1), (0, 1, 1, 0)]),
    ("a || b || c", lambda a, b, c, d: OR(OR(a, b), c), [(0x1234, 0, 0, 0), (0, 0, 0x4000, 0), (0, 0, 0, 5)]),
    ("a && b && c", lambda a, b, c, d: AND(AND(a, b), c), [(0x1234, 5, 0x100, 0), (0x1234, 5, 0, 0)]),
    ("(a || b) + (c && d)", lambda a, b, c, d: OR(a, b) + AND(c, d), [(5, 0, 9, 9), (0, 0, 9, 9)]),
    ("a || b + 1", lambda a, b, c, d: OR(a, (b + 1) & M), [(0, 0xFFFF, 0, 0), (0, 3, 0, 0)]),
    ("!(a || b) + 1", lambda a, b, c, d: NOT(OR(a, b)) + 1, [(0, 0, 0, 0), (0x300, 0, 0, 0)]),
    ("!(a || b) && c", lambda a, b, c, d: AND(NOT(OR(a, b)), c), [(0, 0, 9, 0), (4, 0, 9, 0)]),
    # unary scope
    ("!a + 1", lambda a, b, c, d: (NOT(a) + 1) & M, [(0, 0, 0, 0), (5, 0, 0, 0)]),
    ("!a = b", lambda a, b, c, d: EQ(NOT(a), b), [(0, 1, 0, 0), (5, 0, 0, 0), (5, 5, 0, 0)]),
    ("#a + 1", lambda a, b, c, d: (DEREF(a) + 1) & M, [(MEM, 0, 0, 0)]),
    ("#a & b", lambda a, b, c, d: DEREF(a) & b, [(MEM, 0xFF00, 0, 0)]),
    ("~a & b", lambda a, b, c, d: INV(a) & b, [(0x0F0F, 0x00FF, 0, 0)]),
    ("~a | b", lambda a, b, c, d: INV(a) | b, [(0x0F0F, 0x00F0, 0, 0)]),
    ("!!a + 1", lambda a, b, c, d: NOT(NOT(a)) + 1, [(0, 0, 0, 0), (0x300, 0, 0, 0)]),
    ("#~a", lambda a, b, c, d: DEREF(INV(a)), [(INV(MEM), 0, 0, 0)]),
    ("#~a + 1", lambda a, b, c, d: DEREF(INV(a)) + 1, [(INV(MEM), 0, 0, 0)]),
    # left associativity
    ("a - b - c", lambda a, b, c, d: (a - b - c) & M, [(10, 3, 2, 0)]),
    ("a / b / c", lambda a, b, c, d: a // b // c, [(100, 5, 2, 0)]),
    ("a % b % c", lambda a, b, c, d: a % b % c, [(100, 33, 5, 0)]),
    ("a / b * c", lambda a, b, c, d: a // b * c & M, [(7, 2, 3, 0)]),
    ("a - b + c", lambda a, b, c, d: (a - b + c) & M, [(10, 3, 2, 0)]),
    ("a << b << c", lambda a, b, c, d: SHL(SHL(a, b), c), [(1, 2, 3, 0)]),
    ("a >> b >> c", lambda a, b, c, d: a >> b >> c, [(0x800, 3, 2, 0)]),
    ("a < b < c", lambda a, b, c, d: LT(LT(a, b), c), [(1, 2, 3, 0), (2, 1, 3, 0)]),
    ("a = b = c", lambda a, b, c, d: EQ(EQ(a, b), c), [(1, 1, 1, 0), (2, 2, 2, 0), (1, 2, 0, 0)]),
]

# the 0/1 value of && and || in a return, an assignment and an argument (the operand values are not 0/1)
LOGIC = [e for e in EXPRESSIONS if "&&" in e[0] or "||" in e[0]]
LOGIC_KINDS = ("asg", "arg")

# unparenthesised conditions: operands for each truth combination of `a < b` and `c < d`
CONDITION_TUPLES = [(1, 2, 1, 2), (1, 2, 2, 1), (2, 1, 1, 2), (2, 1, 2, 1), (0x8000, 0x9000, 3, 0xFFFF),
                    (0xFFFF, 0, 0, 0xFFFF), (5, 5, 0x100, 0xFF)]


def conditions_model(a, b, c, d):
    word = 0
    if a < b and c < d:
        word |= 1
    if a < b or c < d:
        word |= 2
    if not (a < b and c < d):
        word |= 4
    n = 0
    while a < b and c < d:
        n += 1
        a = b
    word |= n << 8
    n = 0
    while a < b or c < d:
        n += 1
        if a < b:
            a = b
        else:
            c = d
    word |= n << 12
    return word


CONDITION_FUNC = """word cond(word a, word b, word c, word d)
{
    word r;
    word n;
    r <- 0;
    if(a < b && c < d) { r <- r | 1; }
    if(a < b || c < d) { r <- r | 2; }
    if(!(a < b && c < d)) { r <- r | 4; }
    n <- 0;
    while(a < b && c < d) { n <- n + 1; a <- b; }
    r <- r | (n << 8);
    n <- 0;
    while(a < b || c < d)
    {
        n <- n + 1;
        if(a < b) { a <- b; } else { c <- d; }
    }
    r <- r | (n << 12);
    return r;
}
"""


def hexw(value):
    return "0x%04x" % value


def build_program():
    funcs = ["word idw(word v)\n{\n    return v;\n}\n"]
    main = ["    poke16(%s, %s);" % (hexw(MEM), hexw(MEMVAL))]
    expected = []

    def add(name, text, model, tuples, kind="ret"):
        if kind == "ret":
            body = "    return %s;" % text
        elif kind == "asg":
            body = "    word r;\n    r <- %s;\n    return r;" % text
        else:
            body = "    return idw(%s);" % text
        funcs.append("word %s(word a, word b, word c, word d)\n{\n%s\n}\n" % (name, body))
        for t in tuples:
            main.append("    putw(%s(%s));" % (name, ", ".join(hexw(v) for v in t)))
            main.append("    putnl();")
            expected.append(("%s [%s] %s" % (text, kind, t), "%04X" % (model(*t) & M)))

    for i, (text, model, tuples) in enumerate(EXPRESSIONS):
        add("e%d" % i, text, model, tuples)
    for i, (text, model, tuples) in enumerate(LOGIC):
        for kind in LOGIC_KINDS:
            add("%s%d" % (kind, i), text, model, tuples, kind)
    funcs.append(CONDITION_FUNC)
    for t in CONDITION_TUPLES:
        main.append("    putw(cond(%s));" % ", ".join(hexw(v) for v in t))
        main.append("    putnl();")
        expected.append(("conditions %s" % (t,), "%04X" % conditions_model(*t)))
    program = "\n".join(["#code 0x6000", "#heap 0xc000", "", "#include std.b", "#include bdosh.b",
                         "#include stdio.b", ""] + funcs + ["byte main()", "{"] + main +
                        ['    putsnl("done");', "    return 0;", "}", ""])
    return program, expected


class PrecedenceTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build_obj(self, folder, program):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(program)
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder)
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            return handle.read()

    def test_precedence(self):
        program, expected = build_program()
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.build_obj(tmp, program)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EPREC.PRG", obj)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprec\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk},
                                max_instructions=MAX_INSTRUCTIONS)
        h.assert_markers(out, [b"A>e2eprec", b"done"])
        section = re.search(rb"A>e2eprec[^\n]*\n(.*?)(?=A>)", out, re.S)
        self.assertIsNotNone(section, "no output:\n%s" % out.decode("latin-1")[-1500:])
        lines = [l.strip().upper() for l in section.group(1).decode("latin-1").split("\n") if l.strip()]
        lines = [l for l in lines if re.fullmatch(r"[0-9A-F]+", l)]
        self.assertEqual(len(lines), len(expected))
        for (label, want), got in zip(expected, lines):
            self.assertEqual(got, want, label)


if __name__ == "__main__":
    unittest.main()
