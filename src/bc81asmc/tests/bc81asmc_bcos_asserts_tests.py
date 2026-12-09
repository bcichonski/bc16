import contextlib
import io
import os
import sys
import unittest

import bc81asmc
from bc81asmc_diag import AssemblerError
from bc81asmc_grammar import program

BCOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bcOS', 'bcos.basm')
SRC_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if SRC_DIR not in sys.path:
    sys.path.append(SRC_DIR)
import bcos_rom  # noqa: E402  (the ROM text: bcos.basm and its modules joined, D-14)


def read(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read().replace('\r\n', '\n')


def insert_before_label(source, label, text):
    lines = source.split('\n')
    idx = [i for i, l in enumerate(lines) if l.startswith(label + ':')]
    assert len(idx) == 1, label
    lines.insert(idx[0], text)
    return '\n'.join(lines)


def compile_source(source):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.compile(program.parse(source), False)


def messages_of(source):
    with contextlib.redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(AssemblerError) as cm:
            bc81asmc.compile(program.parse(source), False)
    return [d.message for d in cm.exception.diagnostics]


class TestBcosInSourceContract(unittest.TestCase):
    """The asserts live in bcos.basm itself, so the ROM build enforces the contract."""

    def test_committed_bcos_assembles_without_appended_asserts(self):
        compile_source(bcos_rom.joined_text())

    def test_byte_before_os_metacall_fails_in_source(self):
        src = insert_before_label(bcos_rom.joined_text(), 'os_metacall', '                 nop')
        msgs = messages_of(src)
        self.assertTrue(any('os_metacall' in m for m in msgs), msgs)

    def test_extra_byte_before_bdiocall_slot_fails_in_source(self):
        src = insert_before_label(bcos_rom.joined_text(), 'os_bdiocall_slot', '                 .db 0x00')
        msgs = messages_of(src)
        self.assertTrue(any('os_bdiocall_slot' in m for m in msgs), msgs)
        self.assertTrue(any('os_vartab' in m for m in msgs), msgs)

    def test_padding_before_user_mem_fails_in_source(self):
        padding = '\n'.join(['                 nop'] * 0x400)
        src = insert_before_label(bcos_rom.joined_text(), 'user_mem', padding)
        msgs = messages_of(src)
        self.assertTrue(any('user_mem' in m for m in msgs), msgs)


if __name__ == '__main__':
    unittest.main()
