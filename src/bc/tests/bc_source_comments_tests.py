"""Optional original file and line comments in flat and object-mode assembly."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import bc
import bc_ir
from bc_ast import Context
from bc_grammar import program


SRC = Path(__file__).resolve().parents[2]
BC = SRC / 'bc' / 'bc.py'
ASM = SRC / 'bc81asmc' / 'bc81asmc.py'
COMMENT = re.compile(rb'^; (?:main|part)\.b:[0-9]+\r?\n', re.MULTILINE)

MAIN = """#code 0x6000
#heap 0xf000
#include part.b

byte main() {
    word x;
    x <- twice(1); x <- x + 1;
    while (x) {
        if (x = 2) {
            twice(x);
        } else {
            asm 0;
        }
        x <- x - 1;
    }
    if (x) { return 1; }
    else
        return 0;
}
"""

PART = """// included as a part in object mode
word unused() {
    return 42;
}

word twice(word n) {
    // a comment
    return n + n;
}
"""


class SourceCommentsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'main.b').write_text(MAIN, encoding='utf8')
        (self.root / 'part.b').write_text(PART, encoding='utf8')

    def run_py(self, script, *args, status=0):
        result = subprocess.run([sys.executable, script, *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def outputs(self, obj, *flags):
        if obj:
            self.run_py(BC, '--obj', *flags, 'main.b')
            assembly, binary = 'main.obj.basm', 'main.o'
        else:
            self.run_py(BC, *flags, 'main.b')
            assembly, binary = 'main.basm', 'main.btap'
            self.run_py(ASM, assembly)
        return (self.root / assembly).read_bytes(), (self.root / binary).read_bytes()

    def test_only_source_lines_are_added_and_assembled_bytes_match(self):
        for obj in (False, True):
            with self.subTest(obj=obj):
                plain, binary = self.outputs(obj)
                self.assertNotRegex(plain, COMMENT)
                marked, marked_binary = self.outputs(obj, '--source-comments')
                self.assertEqual(binary, marked_binary)
                self.assertEqual(plain, COMMENT.sub(b'', marked))
                lines = [line.strip().decode() for line in COMMENT.findall(marked)]
                part = [2, 3, 6, 8] if obj else [6, 8]
                main = [5, 7, 8, 9, 10, 12, 14, 16, 18]
                self.assertEqual(lines, ['; part.b:{}'.format(n) for n in part] +
                                 ['; main.b:{}'.format(n) for n in main])
                self.assertRegex(marked, rb'; part.b:6\r?\n;FUNCTION twice')
                self.assertRegex(marked, rb'; main.b:12\r?\n +\.db 0x00')

    def test_same_line_functions_after_dead_code_elimination(self):
        source = 'word dead() { return 1; } word live() { return 2; } byte main() { return live(); }'
        (self.root / 'main.b').write_text(source, encoding='utf8')
        self.run_py(BC, '--source-comments', 'main.b')
        text = (self.root / 'main.basm').read_text(encoding='utf8')
        self.assertNotIn(';FUNCTION dead', text)
        self.assertIn('; main.b:1\n;FUNCTION live', text)
        self.assertEqual(text.count('; main.b:1'), 1)

    def test_strict_ops_and_recorded_ir(self):
        text, source_map = bc.preprocess_with_map(PART, False, '.', obj=True, filename='part.b')
        ast = program.parse(text)
        plain = Context(obj=True, source_map=source_map)
        marked = Context(obj=True, source_map=source_map, source_comments=True)
        for context in (plain, marked):
            context.strict_ops = True
            ast.emit(context)
        self.assertIn('; part.b:8', marked.basm)
        self.assertEqual(plain.ir_functions, marked.ir_functions)
        self.assertEqual(bc_ir.encode_context(plain), bc_ir.encode_context(marked))

    def test_modes_without_assembly_are_usage_errors(self):
        for mode in ('--tok', '--ir'):
            with self.subTest(mode=mode):
                result = self.run_py(BC, mode, '--source-comments', 'main.b', status=2)
                self.assertIn('--source-comments cannot be combined', result.stderr)
                self.assertIn(mode, result.stderr)

    def test_help_describes_source_comments(self):
        help_text = self.run_py(BC, '--help').stdout
        self.assertIn('--source-comments', help_text)
        self.assertIn('file:line', help_text)
