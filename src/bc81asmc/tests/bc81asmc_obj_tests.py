"""Object mode (`--obj`, #115): records, fixes, sections, symbol classes, errors, and the consistency of
the object with the flat assembly (a test-side resolver lays the sections out at the flat base and applies
every fix with the flat-mode arithmetic)."""
import contextlib
import glob
import io
import os
import tempfile
import unittest

import bc81asmc
from bc81asmc_diag import AssemblerError

import bof
import bcos_rom  # the ROM: bcos.basm and its modules, linked (G18, D-12)

HERE = os.path.dirname(os.path.abspath(__file__))
ASM_DIR = os.path.dirname(HERE)
SRC_DIR = os.path.dirname(ASM_DIR)

# doc 07 "Object file format", worked example HELLO.O (99 bytes)
HELLO_O = bytes.fromhex(
    'b0 06 02 48 45 4c 4c 4f'
    'de 05 53 54 44 49 4f'
    '55 06 46 5f 6d 61 69 6e'
    '91 06 46 5f 6d 61 69 6e'
    'c0 06 18 00 14 00 11 00'
    'fb 03 01 80 00'
    'ee 0d 73 74 61 63 6b 76 61 72 38 73 74 31 36'
    'c0 03 a8 00 00'
    'f1 01 01'
    'ee 06 46 5f 70 75 74 73'
    'c0 08 a8 00 01 18 00 14 00 b0'
    'f1 01 01'
    '1a 02 00 00'
    'c0 03 68 69 00'
    'ed 00')

HELLO_BASM = ("#link stdio\n"
              ".global F_main\n"
              ".extern stackvar8st16\n"
              ".extern F_puts\n"
              ".sect F_main\n"
              "F_main:   mov csci, :DATA0020\n"
              "          mov a, 0x00\n"
              "          cal :stackvar8st16\n"
              "          cal :F_puts\n"
              "          mov cs, 0x00\n"
              "          mov ci, 0x00\n"
              "          ret\n"
              "DATA0020: .db 'hi', 0x00\n")

# a relocatable module with every reference form, several sections (implicit first, an empty one,
# a label on a .sect line), global labels, an exported and a local .def, forward and backward references;
# the relative references to local labels in other sections and to globals keep REL7/REL15 fixes (#188)
MULTI = (".global entry\n"
         ".global far\n"
         ".global value\n"
         ".def value, 0x1234\n"
         ".def local, 0x0f0e\n"
         "pre:    nop\n"
         "        jmr z, :pre\n"
         ".sect first\n"
         "entry:  cal :far\n"
         "        cal :pre\n"
         "        mov csci, :tail\n"
         "        mov dsdi, :local\n"
         "        mov csci, :value\n"
         "back:   jmr nz, :back\n"
         "        jmr z, :fwd\n"
         "        jrx z, :far\n"
         "        jrx nz, :back\n"
         "        clr :entry\n"
         "        clr :tail\n"
         "        jmp z, :fwd\n"
         "fwd:    .db :tail, hi(:far), lo(:far), :local, hi(:local), lo(:value), 0x01, 'ab'\n"
         ".sect empty\n"
         "far:    .sect second\n"
         "        jmr z, :fwd\n"
         "        cal :entry\n"
         "        jmp nz, :back\n"
         "tail:   .db :entry, 0x00\n"
         "        ret\n")


def obj(text, name='prog.basm', directory=None):
    path = os.path.join(directory, name) if directory else name
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(text, path, obj=True)


def flat(text, name='prog.basm'):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(text, name)


def obj_errors(text, name='prog.basm'):
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            bc81asmc.assemble_text(text, name, obj=True)
        except AssemblerError as error:
            return error.diagnostics
    raise AssertionError('no error')


def records(data):
    return bof.read_records(data)


def tags(data):
    return [r.tag for r in records(data)]


def sign_magnitude(diff, bits):
    if diff < 0:
        return (-diff) | (1 << (bits - 1))
    return diff


def resolve(data, base):
    """Lay the sections out in order (a SECTSTAT after the previous section, starting at `base`; a SECTABS at
    its address) and apply every fix with the flat-mode arithmetic. Returns (start address, image bytes)."""
    recs = records(data)
    sections = []          # [address, bytearray]
    symbols = []           # names of the EXTRN records
    globals_ = {}
    locals_ = {}
    pending = []           # (section index, offset of the CODE record in it, record)
    current = None
    code_start = 0
    for r in recs:
        if r.tag == bof.TAG_SECTSTAT:
            address = sections[-1][0] + len(sections[-1][1]) if sections else base
            sections.append([address, bytearray()])
            current = sections[-1]
        elif r.tag == bof.TAG_SECTABS:
            sections.append([r.fields['address'], bytearray()])
            current = sections[-1]
        elif r.tag == bof.TAG_EXTRN:
            symbols.append(r.fields['name'])
        elif r.tag == bof.TAG_GLOBL:
            globals_[r.fields['name']] = current[0] + len(current[1])
        elif r.tag == bof.TAG_ABS:
            globals_[r.fields['name']] = r.fields['value']
        elif r.tag == bof.TAG_LABEL:
            locals_[r.fields['n']] = current[0] + len(current[1])
        elif r.tag == bof.TAG_CODE:
            code_start = len(current[1])
            current[1] += r.fields['bytes']
        elif r.tag in bof.FIX_SPAN:
            pending.append((current, code_start, r))

    def address_of(target):
        if target & bof.LOCAL_LABEL_FLAG:
            return locals_[target & 0x7fff]
        return globals_[symbols[target]]

    for section, start, r in pending:
        image = section[1]
        if r.tag in bof.FIX_OFFSET_ONLY:
            entries = [(o, image[start + o] << 8 | image[start + o + 1]) for o in r.fields['offsets']]
        else:
            entries = r.fields['entries']
        for o, target in entries:
            at = start + o
            place = section[0] + at
            value = address_of(target)
            if r.tag == bof.FIX_ABS16:
                image[at], image[at + 1] = value >> 8, value & 0xff
            elif r.tag == bof.FIX_REL15:
                diff = sign_magnitude(value - place - 1, 16)
                image[at], image[at + 1] = diff >> 8, diff & 0xff
            elif r.tag == bof.FIX_HI8:
                image[at] = value >> 8
            elif r.tag == bof.FIX_LO8:
                image[at] = value & 0xff
            elif r.tag == bof.FIX_REL7:
                image[at] = sign_magnitude(value - place + 1, 8)
            elif r.tag == bof.FIX_HILO:
                image[at], image[at + 2] = value >> 8, value & 0xff
    start = sections[0][0]
    out = bytearray()
    for address, image in sections:
        assert address == start + len(out), 'sections are not contiguous'
        out += image
    return start, bytes(out)


def read_source(path):
    with open(path, 'r', encoding='utf8') as f:
        return f.read()


class TestHello(unittest.TestCase):
    def test_doc07_hello_o_byte_exact(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'stdio.h'), 'w') as f:
                f.write('#define STDIO_H 1\n')
            context = obj(HELLO_BASM, 'hello.basm', d)
        # frozen BOF v1 example: HELLO.O is 99 bytes
        self.assertEqual(len(context.object_bytes), 99)
        self.assertEqual(context.object_bytes, HELLO_O)

    def test_link_from_header_is_written_at_include_line(self):
        source = HELLO_BASM.replace('#link stdio\n', '#include stdio.h\n')
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'stdio.h'), 'w') as f:
                f.write('#link stdio\n')
            context = obj(source, 'hello.basm', d)
        self.assertEqual(context.object_bytes, HELLO_O)


class TestFixKinds(unittest.TestCase):
    def fixes(self, data):
        """(tag, offset in its CODE record, target, CODE bytes)."""
        result = []
        code = b''
        for r in records(data):
            if r.tag == bof.TAG_CODE:
                code = r.fields['bytes']
            elif r.tag in bof.FIX_OFFSET_ONLY:
                result.extend((r.tag, o, code[o] << 8 | code[o + 1], code) for o in r.fields['offsets'])
            elif r.tag in bof.FIX_SPAN:
                result.extend((r.tag, o, t, code) for o, t in r.fields['entries'])
        return result

    def one_fix(self, line, kind, offset):
        data = obj("x: nop\n" + line + "\n").object_bytes
        found = self.fixes(data)
        self.assertEqual(len(found), 1, found)
        tag, off, target, code = found[0]
        self.assertEqual((tag, off), (kind, offset))
        self.assertEqual(target, bof.local_label_target(0))
        return code

    def test_cal_is_abs16_with_target_in_placeholder(self):
        code = self.one_fix('cal :x', bof.FIX_ABS16, 2)
        self.assertEqual(code[2:4], b'\x80\x00')

    def test_db_label_is_abs16(self):
        code = self.one_fix('.db 0x01, :x', bof.FIX_ABS16, 2)
        self.assertEqual(code[1:4], b'\x01\x80\x00')

    def test_jrx_and_clr_are_rel15(self):
        # a local label in another section: the jump stays a fix (#188 fills same-section ones)
        for line in ('jrx z, :x', 'clr :x'):
            data = obj("x: nop\n.sect s\n" + line + "\n").object_bytes
            (tag, off, target, code), = self.fixes(data)
            self.assertEqual(tag, bof.FIX_REL15, line)
            self.assertEqual(target, 0x8000)
            self.assertEqual(code[off:off + 2], b'\x80\x00')

    def test_hi_and_lo_bytes(self):
        data = obj("x: nop\n.db hi(:x), lo(:x)\n").object_bytes
        found = [(t, o, tg, c[o]) for t, o, tg, c in self.fixes(data)]
        self.assertEqual(found, [(bof.FIX_HI8, 1, 0x8000, 0), (bof.FIX_LO8, 2, 0x8000, 0)])

    def test_jmp_is_lo8(self):
        data = obj("x: nop\njmp z, :x\n").object_bytes
        (tag, off, target, code), = self.fixes(data)
        self.assertEqual((tag, off, target, code[off]), (bof.FIX_LO8, 2, 0x8000, 0))

    def test_jmr_is_rel7(self):
        # a local label in another section: the jump stays a fix (#188 fills same-section ones)
        data = obj("x: nop\n.sect s\njmr z, :x\n").object_bytes
        (tag, off, target, code), = self.fixes(data)
        self.assertEqual((tag, off, target, code[off]), (bof.FIX_REL7, 1, 0x8000, 0))

    def test_mv_is_hilo(self):
        data = obj("x: nop\nmov dsdi, :x\n").object_bytes
        (tag, off, target, code), = self.fixes(data)
        self.assertEqual((tag, off, target), (bof.FIX_HILO, 2, 0x8000))
        self.assertEqual((code[off], code[off + 2]), (0, 0))

    def test_forward_and_backward_references_number_by_first_appearance(self):
        # #188: numbered in definition order among the labels with a LABEL record; b is never used
        data = obj("a: cal :c\nb: cal :a\nc: nop\n").object_bytes
        recs = records(data)
        labels = [r.fields['n'] for r in recs if r.tag == bof.TAG_LABEL]
        self.assertEqual(labels, [0, 1])   # a=0, c=1
        code = b''.join(r.fields['bytes'] for r in recs if r.tag == bof.TAG_CODE)
        self.assertEqual(code[1:3], b'\x80\x01')
        self.assertEqual(code[4:6], b'\x80\x00')

    def test_long_db_lo_list_continues(self):
        count = 100
        items = ', '.join('lo(:x)' for _ in range(count))
        data = obj("x: .db " + items + "\n").object_bytes
        recs = records(data)
        lo = [r for r in recs if r.tag == bof.TAG_LO8]
        self.assertEqual([len(r.fields['entries']) for r in lo], [85, 15])
        offsets = [o for r in lo for o, _ in r.fields['entries']]
        self.assertEqual(offsets, list(range(count)))
        i = recs.index(lo[0])
        self.assertEqual(recs[i - 1].tag, bof.TAG_CODE)
        self.assertEqual(recs[i + 1], lo[1])

    def test_long_db_split_keeps_abs16_whole(self):
        items = ', '.join(['0x01', '0x02'] + [':x'] * 200)
        data = obj("x: .db " + items + "\n").object_bytes
        recs = records(data)
        codes = [r for r in recs if r.tag == bof.TAG_CODE]
        self.assertEqual([len(c.fields['bytes']) for c in codes], [254, 148])  # 255 would cut an item
        context = flat("x: .db " + items + "\n")
        self.assertEqual(resolve(data, 0)[1], bytes(context.bytes))


class TestSectionsAndSymbols(unittest.TestCase):
    def test_implicit_first_section_named_after_module(self):
        data = obj("nop\n", 'my_prog.basm').object_bytes
        recs = records(data)
        self.assertEqual(recs[0].fields['module'], 'MY_PROG')
        self.assertEqual((recs[1].tag, recs[1].fields['name']), (bof.TAG_SECTSTAT, 'MY_PROG'))

    def test_file_starting_with_sect_has_no_implicit_section(self):
        data = obj(".sect code\nnop\n").object_bytes
        self.assertEqual([r.fields['name'] for r in records(data) if r.tag == bof.TAG_SECTSTAT], ['code'])

    def test_multiple_and_empty_sections(self):
        data = obj("nop\n.sect a\n.sect b\nnop\n").object_bytes
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_SECTSTAT,
                                      bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_END])

    def test_label_at_section_offset_zero_and_on_sect_line(self):
        data = obj(".global g\nnop\nl: .sect s\ng: nop\ncal :l\n").object_bytes
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_SECTSTAT,
                                      bof.TAG_LABEL, bof.TAG_GLOBL, bof.TAG_CODE, bof.TAG_ABS16, bof.TAG_END])
        out = bof.dump(data)
        self.assertIn('label 0 @0000', out)
        self.assertIn("'g' @0000", out)

    def test_org_file_is_one_sectabs(self):
        data = obj(".org 0x0e00\n.def k, 0x0001\nstart: nop\ncal :start\n", 'boot.basm').object_bytes
        recs = records(data)
        self.assertEqual((recs[1].tag, recs[1].fields['address'], recs[1].fields['name']),
                         (bof.TAG_SECTABS, 0x0e00, 'BOOT'))
        # #188: the address of a local label is final in an .org file, so cal :start is filled in place
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTABS, bof.TAG_CODE, bof.TAG_END])
        self.assertEqual(recs[2].fields['bytes'][2:4], b'\x0e\x00')

    def test_empty_org_file_still_has_its_section(self):
        data = obj(".org 0x0100\n").object_bytes
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTABS, bof.TAG_END])

    def test_exported_def_is_abs_and_referenced_through_extrn(self):
        data = obj(".global k\n.def k, 0x1234\nnop\ncal :k\n").object_bytes
        recs = records(data)
        self.assertEqual((recs[1].tag, recs[1].fields['value'], recs[1].fields['name']), (bof.TAG_ABS, 0x1234, 'k'))
        self.assertIn(bof.TAG_EXTRN, tags(data))

    def test_local_def_resolved_in_place(self):
        data = obj(".def k, 0x1234\ncal :k\nmov csci, :k\n").object_bytes
        recs = records(data)
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_END])
        code = recs[2].fields['bytes']
        self.assertEqual(code[1:3], b'\x12\x34')
        self.assertEqual((code[4], code[6]), (0x12, 0x34))

    def test_extrn_at_first_use_for_globals_and_externals(self):
        data = obj(".global g\n.extern e\ng: nop\ncal :e\ncal :g\ncal :e\n").object_bytes
        recs = records(data)
        self.assertEqual([r.fields['name'] for r in recs if r.tag == bof.TAG_EXTRN], ['e', 'g'])
        i = [r.tag for r in recs].index(bof.TAG_EXTRN)
        self.assertEqual(recs[i - 1].tag, bof.TAG_CODE)    # the ee flushed the open CODE record

    def test_need_per_link_occurrence_with_repeats(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'lib.h'), 'w') as f:
                f.write('#link stdio\n')
            data = obj("#link stdio\nnop\n#include lib.h\n#link std\nnop\n", 'p.basm', d).object_bytes
        recs = records(data)
        self.assertEqual([(r.tag, r.fields.get('name')) for r in recs[1:-1]],
                         [(bof.TAG_NEED, 'STDIO'), (bof.TAG_SECTSTAT, 'P'), (bof.TAG_CODE, None),
                          (bof.TAG_NEED, 'STDIO'), (bof.TAG_NEED, 'STD'), (bof.TAG_CODE, None)])

    def test_assert_evaluated_in_org_file(self):
        obj(".org 0x0100\nnop\ne: .assert :e <= 0x0101\n")
        diags = obj_errors(".org 0x0100\nnop\ne: .assert :e <= 0x0100\n")
        self.assertIn('assertion failed', diags[0].message)

    def test_assert_on_label_skipped_with_warning_in_relocatable(self):
        context = obj("nop\ne: .assert :e <= 0x0000\n")
        self.assertEqual(len(context.warnings), 1)
        w = context.warnings[0]
        self.assertEqual((w.severity, w.line, w.column), ('warning', 2, 12))
        self.assertEqual(w.message, ".assert not checked with --obj: ':e' is relocatable")
        self.assertTrue(context.object_bytes)

    def test_assert_on_defs_evaluated_in_relocatable(self):
        diags = obj_errors(".def a, 0x0002\nnop\n.assert :a < 0x0001\n")
        self.assertIn('assertion failed', diags[0].message)

    def test_no_relative_range_check(self):
        # only for a jump to another section: the linker checks it (#188 checks same-section jumps)
        filler = '.db ' + ', '.join(['0x00'] * 200) + '\n'
        obj("x: nop\n" + filler + ".sect s\n" + filler + "jmr z, :x\n")


class TestErrors(unittest.TestCase):
    def one(self, text, line, fragment):
        diags = obj_errors(text)
        self.assertEqual(len([d for d in diags if d.severity == 'error']), 1, diags)
        d = [d for d in diags if d.severity == 'error'][0]
        self.assertEqual(d.line, line, d)
        self.assertIn(fragment, d.message)
        return d

    def test_sect_in_org_file(self):
        self.one(".org 0x0100\nnop\n.sect s\n", 3, '.sect is not allowed in an .org file')

    def test_org_after_sect_global_extern(self):
        for first in ('.sect s', '.global g', '.extern e'):
            text = first + "\n.org 0x0100\n" + ("g: nop\n" if 'global' in first else "nop\n")
            self.one(text, 2, '.org must come before .sect, .global and .extern')

    def test_duplicate_section(self):
        self.one(".sect s\nnop\n.sect s\n", 3, "duplicate section 's' (first started at line 1)")

    def test_global_never_defined(self):
        d = self.one("nop\n.global g\n", 2, "'.global g' is never defined")
        self.assertEqual(d.column, 9)

    def test_extern_defined(self):
        self.one(".extern e\ne: nop\n", 2, "'e' is declared .extern (line 1) and must not be defined")
        self.one(".extern e\n.def e, 0x0001\n", 2, "'e' is declared .extern")

    def test_global_and_extern(self):
        self.one(".global g\n.extern g\ng: nop\n", 2, "both .global and .extern")

    def test_declaration_after_use_or_definition(self):
        # #188: accepted, the names are classified after the whole source
        self.assertEqual(obj("cal :g\n.global g\ng: nop\n").object_bytes,
                         obj(".global g\ncal :g\ng: nop\n").object_bytes)
        self.assertEqual(obj("g: nop\n.global g\n").object_bytes, obj(".global g\ng: nop\n").object_bytes)
        self.assertEqual(obj("cal :e\n.extern e\n").object_bytes, obj(".extern e\ncal :e\n").object_bytes)

    def test_repeated_declaration_is_harmless(self):
        obj(".global g\n.global g\ng: nop\n")

    def test_def_used_before_defined(self):
        # #188: accepted, the value is filled in place as when the .def comes first
        self.assertEqual(obj("cal :k\n.def k, 0x0001\n").object_bytes,
                         obj(".def k, 0x0001\ncal :k\n").object_bytes)

    def test_undefined_label(self):
        self.one("cal :nowhere\n", 1, "undefined label ':nowhere'")

    def test_relative_jump_to_local_def_in_relocatable(self):
        self.one(".def k, 0x0001\njmr z, :k\n", 2, "relative jump to the constant ':k'")

    def test_flat_mode_unaffected_by_object_rules(self):
        # declarations after use are fine without --obj
        flat("cal :g\n.global g\ng: nop\n")


def fix_records(data):
    return [r for r in records(data) if r.tag in bof.FIX_SPAN]


def label_records(data):
    return [r for r in records(data) if r.tag == bof.TAG_LABEL]


def code_bytes(data):
    return b''.join(r.fields['bytes'] for r in records(data) if r.tag == bof.TAG_CODE)


class TestTwoPass(unittest.TestCase):
    """#188: names classified after the whole source, final local label values filled in place, LABEL records
    only for the targets of remaining fixes, numbered in definition order."""

    def assert_filled_like_flat(self, text, name='prog.basm'):
        data = obj(text, name).object_bytes
        self.assertEqual(fix_records(data), [])
        self.assertEqual(label_records(data), [])
        self.assertEqual(code_bytes(data), bytes(flat(text, name).bytes))
        return data

    def test_same_section_relative_jumps_filled_forward_and_backward(self):
        for line in ('jmr z, :{0}', 'jrx nz, :{0}', 'clr :{0}'):
            with self.subTest(line=line):
                self.assert_filled_like_flat("b: nop\n" + line.format('b') + "\n" + line.format('f') + "\nf: ret\n")

    def test_same_section_relative_jumps_filled_in_explicit_section(self):
        text = ".sect s\nb: nop\njmr z, :f\njrx z, :b\nf: clr :b\n"
        data = self.assert_filled_like_flat(text)
        self.assertEqual([r.fields['name'] for r in records(data) if r.tag == bof.TAG_SECTSTAT], ['s'])

    def test_label_on_sect_line_is_in_the_new_section(self):
        data = obj("nop\nl: .sect s\njmr z, :l\n").object_bytes
        self.assertEqual(fix_records(data), [])
        self.assertEqual(label_records(data), [])

    def test_same_section_relative_out_of_range_is_positioned_error_like_flat(self):
        filler = '.db ' + ', '.join(['0x00'] * 200) + '\n'
        for text in ("x: nop\n" + filler + "jmr z, :x\n",
                     "jrx z, :y\n" + filler * 200 + "y: nop\n",
                     ".sect s\nclr :y\n" + filler * 200 + "y: nop\n"):
            with self.subTest(text=text[:20]):
                diags = obj_errors(text)
                with self.assertRaises(AssemblerError) as raised:
                    flat(text)
                expected = [(d.line, d.column, d.message, d.severity) for d in raised.exception.diagnostics]
                self.assertEqual([(d.line, d.column, d.message, d.severity) for d in diags], expected)
                self.assertIn('too far away for relative', diags[0].message)

    def test_cross_section_relative_jump_is_fix_and_label(self):
        data = obj("x: nop\n.sect s\njmr z, :x\njrx z, :x\n").object_bytes
        self.assertEqual([r.fields['n'] for r in label_records(data)], [0])
        self.assertEqual(sorted(r.tag for r in fix_records(data)), sorted([bof.FIX_REL7, bof.FIX_REL15]))

    def test_unreferenced_label_has_no_label_record(self):
        data = obj("a: nop\nb: nop\n").object_bytes
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_END])
        self.assertEqual(code_bytes(data), b'\x00\x00')

    def test_label_with_only_relative_references_has_no_label_record(self):
        data = obj("x: nop\njmr z, :x\nnop\nclr :x\n").object_bytes
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTSTAT, bof.TAG_CODE, bof.TAG_END])

    def test_label_with_an_absolute_reference_has_label_record(self):
        for line in ('cal :x', '.db :x', '.db hi(:x)', '.db lo(:x)', 'jmp z, :x', 'mov csci, :x'):
            with self.subTest(line=line):
                data = obj("jmr z, :x\nx: nop\n" + line + "\n").object_bytes
                self.assertEqual([r.fields['n'] for r in label_records(data)], [0])
                self.assertEqual(len(fix_records(data)), 1)
                self.assertEqual(resolve(data, 0)[1], bytes(flat("jmr z, :x\nx: nop\n" + line + "\n").bytes))

    def test_mixed_relative_and_absolute_references_to_one_label(self):
        text = "x: nop\n.db :x\njmr z, :x\ncal :x\n"
        data = obj(text).object_bytes
        self.assertEqual([(r.tag, len(r.fields['offsets'])) for r in fix_records(data)], [(bof.FIX_ABS16, 2)])
        self.assertEqual([r.fields['n'] for r in label_records(data)], [0])
        self.assertEqual(resolve(data, 0)[1], bytes(flat(text).bytes))

    def test_org_file_absolute_and_relative_references_filled(self):
        text = (".org 0x0e00\n"
                "start: nop\n"
                "       cal :data\n"
                "       mov csci, :data\n"
                "       jmp z, :start\n"
                "       jmr nz, :start\n"
                "       jrx z, :data\n"
                "       clr :start\n"
                "data:  .db :start, hi(:data), lo(:data), 0x00\n")
        data = self.assert_filled_like_flat(text, 'boot.basm')
        self.assertEqual(tags(data), [bof.TAG_HEADER, bof.TAG_SECTABS, bof.TAG_CODE, bof.TAG_END])

    def test_org_file_extern_reference_stays_a_fix(self):
        data = obj(".org 0x0e00\n.extern e\nx: cal :e\ncal :x\n", 'boot.basm').object_bytes
        self.assertEqual(label_records(data), [])
        self.assertEqual([r.tag for r in fix_records(data)], [bof.FIX_ABS16])

    def test_global_label_in_same_section_stays_extrn_fix(self):
        data = obj(".global g\ng: nop\njmr z, :g\n").object_bytes
        self.assertEqual([r.fields['name'] for r in records(data) if r.tag == bof.TAG_EXTRN], ['g'])
        self.assertEqual([r.tag for r in fix_records(data)], [bof.FIX_REL7])
        self.assertEqual(label_records(data), [])

    def test_declarations_after_use_give_the_same_object(self):
        later = ("cal :e\njmr z, :g\ng: nop\ncal :k\nmov csci, :c\n"
                 ".global g\n.extern e\n.def c, 0x1234\n.global k\n.def k, 0x0005\n")
        first = (".global g\n.extern e\n.def c, 0x1234\n.global k\n.def k, 0x0005\n"
                 "cal :e\njmr z, :g\ng: nop\ncal :k\nmov csci, :c\n")
        data = obj(later).object_bytes
        recs = records(data)
        self.assertEqual([r.fields['name'] for r in recs if r.tag == bof.TAG_GLOBL], ['g'])
        self.assertEqual([(r.fields['name'], r.fields['value']) for r in recs if r.tag == bof.TAG_ABS], [('k', 5)])
        self.assertEqual([r.fields['name'] for r in recs if r.tag == bof.TAG_EXTRN], ['e', 'g', 'k'])
        self.assertEqual(code_bytes(data)[-4:], b'\x18\x12\x14\x34')   # mov csci, :c filled in place
        self.assertEqual(sorted(tags(data)), sorted(tags(obj(first).object_bytes)))

    def test_label_numbers_follow_definition_order(self):
        data = obj("a: cal :c\nb: nop\nc: cal :b\n").object_bytes
        recs = records(data)
        numbered = []
        for r in recs:
            if r.tag == bof.TAG_LABEL:
                numbered.append(r.fields['n'])
        self.assertEqual(numbered, [0, 1])          # b (line 2) = 0, c (line 3) = 1, a has no record
        code = code_bytes(data)
        self.assertEqual(code[1:3], b'\x80\x01')    # cal :c
        self.assertEqual(code[5:7], b'\x80\x00')    # cal :b
        self.assertEqual(resolve(data, 0)[1], bytes(flat("a: cal :c\nb: nop\nc: cal :b\n").bytes))

    def test_deterministic_across_processes(self):
        import subprocess
        import sys
        script = ("import sys, contextlib, io, bc81asmc\n"
                  "with contextlib.redirect_stdout(io.StringIO()):\n"
                  "    c = bc81asmc.assemble_text(sys.stdin.read(), 'multi.basm', obj=True)\n"
                  "sys.stdout.write(c.object_bytes.hex())\n")
        outputs = set()
        for seed in ('1', '2', '3'):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            env['PYTHONPATH'] = os.pathsep.join([ASM_DIR, SRC_DIR])
            run = subprocess.run([sys.executable, '-c', script], input=MULTI, capture_output=True, text=True,
                                 cwd=ASM_DIR, env=env, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            outputs.add(run.stdout)
        self.assertEqual(outputs, {obj(MULTI, 'multi.basm').object_bytes.hex()})


def consistency_sources():
    paths = [os.path.join(SRC_DIR, 'bdos', 'boot.basm'), os.path.join(ASM_DIR, 'bcOS', 'bcos.basm')]
    paths += sorted(glob.glob(os.path.join(ASM_DIR, 'examples', '*.basm')))
    return paths


class TestConsistencyWithFlat(unittest.TestCase):
    def check(self, text, name):
        flat_context = flat(text, name)
        data = obj(text, name).object_bytes
        start, image = resolve(data, flat_context.startaddr)
        self.assertEqual(start, flat_context.startaddr, name)
        self.assertEqual(image, bytes(flat_context.bytes), name)

    def test_repo_sources(self):
        for path in consistency_sources():
            with self.subTest(path=path):
                name = path if os.path.basename(path) == 'boot.basm' else os.path.basename(path)
                data = obj(read_source(path), name).object_bytes
                self.assertEqual(sum(1 for t in tags(data) if t == bof.TAG_SECTABS), 1)
                if os.path.basename(path) == 'bcos.basm':
                    self.check_rom()    # D-12: bcos.basm links its modules into the ROM
                else:
                    self.check(read_source(path), name)

    def check_rom(self):
        """`check` for the ROM: the linked image of bcos.basm and its modules against the flat joined text."""
        with tempfile.TemporaryDirectory() as d:
            build = bcos_rom.build(bcos_rom.copy_sources(d))
        self.assertTrue(build.ok, build.text)
        flat_context = flat(bcos_rom.joined_text(), 'bcos.basm')
        self.assertEqual(build.org, flat_context.startaddr, 'bcos.basm')
        self.assertEqual(build.image, bytes(flat_context.bytes), 'bcos.basm')

    def test_multi_section_relocatable(self):
        data = obj(MULTI, 'multi.basm').object_bytes
        present = set(tags(data))
        for kind in bof.FIX_ORDER:
            self.assertIn(kind, present, hex(kind))
        self.assertEqual([r.fields['name'] for r in records(data) if r.tag == bof.TAG_SECTSTAT],
                         ['MULTI', 'first', 'empty', 'second'])
        self.check(MULTI, 'multi.basm')

    def test_deterministic_in_process(self):
        self.assertEqual(obj(MULTI).object_bytes, obj(MULTI).object_bytes)


if __name__ == '__main__':
    unittest.main()
