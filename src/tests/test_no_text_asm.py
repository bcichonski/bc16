"""No B source of bdos, the BC64 toolchain or the bc sample programs (bc/code) holds a text asm statement (#125, #127).

The assembly lives in the .basm modules (C14, C17, D13). A raw-byte statement `asm item, ...;` (#120) is allowed and
so is the word asm in a comment.
"""
import glob
import os
import re
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
FOLDERS = [os.path.join(SRC, "bdos"), os.path.join(SRC, "bcc64"), os.path.join(SRC, "bc", "code")]
TEXT_ASM = re.compile(r'(?:^|[;{}])[ \t]*asm[ \t]*"')


def code_lines(path):
    """The lines of a B source with the // comments and /* */ comments cut."""
    with open(path, encoding="latin-1") as f:
        text = f.read()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return [line.split("//", 1)[0] for line in text.splitlines()]


def sources():
    paths = []
    for folder in FOLDERS:
        for pattern in ("*.b", "*.h"):
            paths += glob.glob(os.path.join(folder, pattern))
    return sorted(paths)


class NoTextAsmTests(unittest.TestCase):
    def test_sources_exist(self):
        self.assertTrue(sources())

    def test_no_text_asm_statement_in_bdos_bcc64_or_bc_code(self):
        found = []
        for path in sources():
            for number, line in enumerate(code_lines(path), 1):
                if TEXT_ASM.search(line):
                    found.append("%s:%d: %s" % (os.path.relpath(path, SRC), number, line.strip()))
        self.assertEqual([], found, "text asm statements found; move them into a .basm module")

    def test_detector_flags_text_asm_only(self):
        self.assertTrue(TEXT_ASM.search('    asm "psh a";'))
        self.assertTrue(TEXT_ASM.search('x <- 1; asm "ret";'))
        self.assertFalse(TEXT_ASM.search("    asm 0x12, :label, hi(:label);"))
        self.assertFalse(TEXT_ASM.search("    foo(1);"))


if __name__ == "__main__":
    unittest.main()
