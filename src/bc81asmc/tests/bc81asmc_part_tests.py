"""Assembler parts (#252, A17): `#include NAME.basm` pastes the assembler lines of NAME.basm at the include line."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

import bc81asmc
import bc81asmc_pre as pre
from bc81asmc_diag import AssemblerError, format_diagnostics
from bc81asmc_listing import format_listing, format_map
import bcos_rom  # the ROM text: bcos.basm and its modules joined (D-14)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(HERE, 'bc81asmc.py')
BCOS = os.path.join(HERE, 'bcOS', 'bcos.basm')

# a flat program: an .org, a #define, a .def, labels, forward and backward references and asserts that cross
# the cut between line 6 and line 7 (the part gets lines 7-12)
FLAT_HEAD = (".org 0x0100\n"
             "#define LIMIT 0x22\n"
             ".def big, 0x1234\n"
             "start:  mov a, LIMIT\n"
             "        cal :tail\n"
             "        jmr z, :start\n")
FLAT_PART = ("middle: .mv csci, :text\n"
             "        mov a, 0x05\n"
             "        .assert :tail > :middle\n"
             "        .assert :big = 0x1234\n"
             "#define STEP 0x03\n"
             "        jmr nz, :middle\n")
FLAT_TAIL = ("tail:   mov a, STEP\n"
             "        ret\n"
             "text:   .db 'ok', 0x00\n"
             "        .assert :start = 0x0100\n")

# an object module: declarations in the main file, a #link and the code in the part
OBJ_HEAD = (".global main\n"
            ".extern helper\n"
            ".sect main\n")
OBJ_PART = ("#link stdio\n"
            "main:   .mv csci, :text\n"
            "        cal :helper\n"
            "        jmr z, :main\n")
OBJ_TAIL = ("        ret\n"
            "text:   .db 'ok', 0x00\n")


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class PartCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf8', newline='') as f:
            f.write(text)
        return path

    def path(self, name):
        return os.path.join(self.dir, name)

    def assemble(self, text, name='prog.basm', obj=False):
        return quiet(bc81asmc.assemble_text, text, self.path(name), obj=obj)

    def errors(self, text, name='prog.basm', obj=False):
        with self.assertRaises(AssemblerError) as caught:
            self.assemble(text, name, obj)
        return caught.exception.diagnostics


class TestIdenticalBytes(PartCase):
    def test_flat_split_equals_unsplit(self):
        whole = self.assemble(FLAT_HEAD + FLAT_PART + FLAT_TAIL, 'whole.basm')
        self.write('prog1.basm', FLAT_PART)
        split = self.assemble(FLAT_HEAD + "#include prog1.basm\n" + FLAT_TAIL)
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))
        self.assertEqual(split.startaddr, whole.startaddr)
        self.assertEqual(format_map('x', split), format_map('x', whole))

    def test_obj_split_equals_unsplit(self):
        whole = self.assemble(OBJ_HEAD + OBJ_PART + OBJ_TAIL, 'prog.basm', obj=True)
        self.write('progp1.basm', OBJ_PART)
        split = self.assemble(OBJ_HEAD + "#include progp1.basm\n" + OBJ_TAIL, 'prog.basm', obj=True)
        self.assertEqual(split.object_bytes, whole.object_bytes)
        self.assertIn(b'STDIO', split.object_bytes)

    def test_nested_parts_equal_unsplit(self):
        whole = self.assemble(FLAT_HEAD + FLAT_PART + FLAT_TAIL)
        self.write('p1.basm', FLAT_PART[:FLAT_PART.index('#define')] + "#include p2.basm\n")
        self.write('p2.basm', FLAT_PART[FLAT_PART.index('#define'):])
        split = self.assemble(FLAT_HEAD + "#include p1.basm\n" + FLAT_TAIL)
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))

    def test_part_with_crlf_endings_and_comment_on_include(self):
        whole = self.assemble(FLAT_HEAD + FLAT_PART + FLAT_TAIL)
        self.write('p1.basm', FLAT_PART.replace('\n', '\r\n'))
        split = self.assemble(FLAT_HEAD + "  #include p1.basm ; the middle\n" + FLAT_TAIL)
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))

    def test_part_may_include_a_header(self):
        self.write('consts.h', "#define LIMIT 0x22\n")
        self.write('p1.basm', "#include consts.h\nstart:  mov a, LIMIT\n")
        split = self.assemble("#include p1.basm\n        ret\n")
        whole = self.assemble("start:  mov a, 0x22\n        ret\n")
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))

    def test_real_bcos_split_in_three_files_equals_rom(self):
        text = bcos_rom.joined_text()
        lines = text.split('\n')[:-1]
        one, two = len(lines) // 3, 2 * len(lines) // 3
        self.write('bcosp1.basm', '\n'.join(lines[one:two] + ['#include bcosp2.basm']) + '\n')
        self.write('bcosp2.basm', '\n'.join(lines[two:]) + '\n')
        main = '\n'.join(lines[:one] + ['#include bcosp1.basm']) + '\n'
        whole = quiet(bc81asmc.assemble_text, text, BCOS)
        self.write('bcos.basm', main)
        split = self.assemble(main, 'bcos.basm')
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))
        self.assertEqual(format_map('bcos.basm', split), format_map('bcos.basm', whole))
        self.assertEqual(pre.expand_source(self.path('bcos.basm')), text)


class TestDiagnostics(PartCase):
    def test_syntax_error_in_part_names_part_line_and_column(self):
        part = self.write('p1.basm', "        nop\n        bogus a\n")
        unsplit = self.errors("        bogus a\n")[0]
        d = self.errors("nop\nnop\n#include p1.basm\nnop\n")[0]
        self.assertEqual((d.file, d.line, d.column, d.message), (part, 2, unsplit.column, unsplit.message))
        block = format_diagnostics([d], 'unused main text', 'prog.basm')
        self.assertTrue(block.startswith('{0}:2:{1}: error: syntax error'.format(part, d.column)), block)
        self.assertEqual(block.split('\n')[1], "        bogus a")

    def test_undefined_label_in_part_names_part_line(self):
        part = self.write('p1.basm', "nop\n        jmr z, :nowhere\n")
        diagnostics = self.errors("nop\n#include p1.basm\n")
        self.assertEqual([(d.file, d.line, d.column) for d in diagnostics], [(part, 2, 16)])
        self.assertIn("undefined label ':nowhere'", diagnostics[0].message)

    def test_main_line_after_a_part_keeps_its_own_number(self):
        self.write('p1.basm', "nop\nnop\nnop\n")
        d = self.errors("nop\n#include p1.basm\n        jmr z, :nowhere\n")[0]
        self.assertEqual((d.file, d.line, d.column), (None, 3, 16))

    def test_duplicate_label_names_the_part_line_in_the_message(self):
        part = self.write('p1.basm', "nop\nhere:   nop\n")
        d = self.errors("#include p1.basm\nhere:   nop\n")[0]
        self.assertEqual((d.file, d.line), (None, 2))
        self.assertIn("duplicate label 'here' (first defined at line 2 of p1.basm)", d.message)
        self.assertTrue(os.path.exists(part))

    def test_obj_error_in_part_names_part(self):
        part = self.write('p1.basm', "nop\n.global nowhere\n")
        d = self.errors("nop\n#include p1.basm\n", obj=True)[0]
        self.assertEqual((d.file, d.line, d.column), (part, 2, 9))
        self.assertIn("'.global nowhere' is never defined", d.message)

    def test_malformed_define_in_part_names_part(self):
        part = self.write('p1.basm', "nop\n#define\n")
        d = self.errors("#include p1.basm\n")[0]
        self.assertEqual((d.file, d.line), (part, 2))
        self.assertIn('malformed #define', d.message)

    def test_missing_part_is_error_at_include_line(self):
        diagnostics = self.errors("nop\n#include nope.basm\nnop\n")
        self.assertEqual(len(diagnostics), 1)
        d = diagnostics[0]
        self.assertEqual((d.file, d.line, d.column), (None, 2, 10))
        self.assertIn("cannot read include file 'nope.basm'", d.message)

    def test_missing_nested_part_is_error_at_include_line_of_the_part(self):
        part = self.write('p1.basm', "nop\n#include nope.basm\n")
        d = self.errors("#include p1.basm\n")[0]
        self.assertEqual((d.file, d.line), (part, 2))

    def test_cycle_is_error(self):
        self.write('p1.basm', "nop\n#include p2.basm\n")
        self.write('p2.basm', "#include p1.basm\n")
        messages = [d.message for d in self.errors("#include p1.basm\n")]
        self.assertTrue(any("include cycle: 'p1.basm'" in m for m in messages), messages)

    def test_part_including_the_main_file_is_a_cycle(self):
        self.write('p1.basm', "#include prog.basm\n")
        messages = [d.message for d in self.errors("#include p1.basm\n")]
        self.assertTrue(any("include cycle: 'prog.basm'" in m for m in messages), messages)


class TestHeaderRulesKept(PartCase):
    def test_body_line_in_a_header_is_still_an_error(self):
        header = self.write('a.h', "byte f(byte x) { return x; }\n")
        d = self.errors("#include a.h\nnop\n")[0]
        self.assertEqual((d.file, d.line), (header, 1))
        self.assertIn('unexpected line in a header', d.message)

    def test_basm_included_from_a_header_is_read_as_a_header(self):
        part = self.write('p1.basm', "nop\n")
        self.write('a.h', "#include p1.basm\n")
        d = self.errors("#include a.h\nnop\n")[0]
        self.assertEqual((d.file, d.line), (part, 1))
        self.assertIn('unexpected line in a header', d.message)

    def test_no_part_means_no_line_map_and_the_same_texts(self):
        self.write('a.h', "#define ONE 1\n")
        text = "#include a.h\nnop\n"
        r = pre.prepass(text, self.path('prog.basm'))
        self.assertIsNone(r.line_map)
        self.assertEqual(r.text, ";\nnop\n")
        self.assertEqual(r.source, text)
        self.assertEqual(r.expanded, text)


class TestListingAndSource(PartCase):
    def test_listing_shows_each_pasted_line_once_in_order(self):
        self.write('p1.basm', "        mov a, 0x05\n        nop\n")
        context = self.assemble(".org 0x0100\nfirst:  nop\n#include p1.basm\n        ret\n")
        rows = format_listing(context.source_text, context).split('\n')[:-1]
        self.assertEqual(rows[2], "                   #include p1.basm")
        self.assertEqual([row[19:].strip() for row in rows],
                         ['.org 0x0100', 'first:  nop', '#include p1.basm', 'mov a, 0x05', 'nop', 'ret'])
        self.assertEqual([row[0:4] for row in rows[3:]], ['0101', '0103', '0104'])

    def test_expand_source_pastes_parts_in_place_of_their_include_line(self):
        self.write('p1.basm', "        nop\n#include p2.basm\n#include a.h\n")
        self.write('p2.basm', "        ret\n")
        self.write('a.h', "#define ONE 1\n")
        main = self.write('prog.basm', ".org 0x0100\n#include p1.basm\nend:    nop\n")
        expanded = pre.expand_source(main)
        self.assertEqual(expanded, ".org 0x0100\n        nop\n        ret\n#include a.h\nend:    nop\n")
        split = quiet(bc81asmc.assemble_text, ".org 0x0100\n#include p1.basm\nend:    nop\n", main)
        whole = quiet(bc81asmc.assemble_text, expanded, main)
        self.assertEqual(bytes(split.bytes), bytes(whole.bytes))

    def test_expand_source_raises_on_a_missing_part(self):
        main = self.write('prog.basm', "#include nope.basm\n")
        with self.assertRaises(AssemblerError):
            pre.expand_source(main)


class TestCommandLine(PartCase):
    def run_asm(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.dir, capture_output=True, text=True)

    def test_error_in_part_on_stderr(self):
        self.write('p1.basm', "nop\n        jmr z, :nowhere\n")
        self.write('prog.basm', "nop\n#include p1.basm\n")
        r = self.run_asm('prog.basm')
        self.assertEqual(r.returncode, 1)
        first = r.stderr.split('\n')[0]
        self.assertTrue(first.endswith("p1.basm:2:16: error: undefined label ':nowhere'"), r.stderr)
        self.assertEqual(r.stderr.split('\n')[1], "        jmr z, :nowhere")

    def test_lst_and_obj_with_a_part(self):
        self.write('p1.basm', "        nop\n")
        self.write('prog.basm', ".org 0x0100\n#include p1.basm\n        ret\n")
        r = self.run_asm('--lst', 'prog.lst', 'prog.basm')
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.path('prog.lst'), encoding='utf8') as f:
            sources = [row[19:].strip() for row in f.read().split('\n')[:-1]]
        self.assertEqual(sources, ['.org 0x0100', '#include p1.basm', 'nop', 'ret'])
        r = self.run_asm('--obj', 'prog.basm')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(self.path('prog.o')))


if __name__ == '__main__':
    unittest.main()
