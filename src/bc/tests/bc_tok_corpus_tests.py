"""`bc --tok` on the real programs and libraries (#130 AC1): every source of the bdos corpus tokenizes, decodes back,
and the decoded tokens, re-spelled as B text, compile in object mode to the same .obj.basm as the source itself."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BC_DIR = os.path.normpath(os.path.join(HERE, '..'))
BC = os.path.join(BC_DIR, 'bc.py')
BDOS = os.path.normpath(os.path.join(HERE, '..', '..', 'bdos'))
if BC_DIR not in sys.path:
    sys.path.append(BC_DIR)

import bc
import bc_tok

PROGRAMS = ['helloworld', 'ls', 'cp', 'rm', 'cha', 'cat', 'texted']
LIBRARIES = ['std', 'stdio', 'strings', 'stdmem', 'bdostls', 'bdosargs', 'bdosh', 'bdioh', 'bdio', 'random']
ADDR_DIRECTIVES = {0: '#code', 1: '#heap', 2: '#codelimit'}


def is_main_part(file_name, main_file):
    """The main file itself or a headerless part file of its module: any .B file (a library comes as its .H)."""
    return file_name == main_file or file_name.endswith('.B')


def respell(tokens, main_file):
    """B text of decoded tokens: directive lines for LINK / ADDR, one line per LINE marker, and for every
    code line whether it comes from the main file. Returns (text, origins of the code lines)."""
    lines = []  # (text, from the main file)
    current = []
    file_name = None
    for kind, value in tokens:
        if kind in ('FILE', 'LINE', 'LINK', 'ADDR'):
            if current:
                lines.append((' '.join(current), is_main_part(file_name, main_file)))
                current = []
        if kind == 'FILE':
            file_name = value
        elif kind == 'LINK':
            lines.append(('#link ' + value, True))
        elif kind == 'ADDR':
            lines.append(('{0} 0x{1:x}'.format(ADDR_DIRECTIVES[value[0]], value[1]), True))
        elif kind == 'LINE':
            pass
        elif kind == 'STR':
            current.append('"' + value + '"')
        elif kind == 'NUM':
            current.append(str(value))
        elif kind == 'ID' and current and current[-1] == ':':
            current[-1] = ':' + value  # a raw asm item :name
        else:
            current.append(value)
    if current:
        lines.append((' '.join(current), is_main_part(file_name, main_file)))
    code = [line for line in lines if not line[0].startswith('#')]
    return '\n'.join(text for text, _ in lines), [main for _, main in code]


def object_basm(text, folder, origins=None):
    """The object-mode .obj.basm text of `text`; `origins` replaces the main-file origins of its code lines."""
    saved = (bc.codeSegment, bc.heapSegment)
    try:
        code = bc.preprocess(text, False, folder, obj=True)
        if origins is not None:
            lines = code.split('\n')
            assert len(lines) == len(origins)
            bc.mainFunctions.clear()
            bc.mainFunctions.update(bc.find_main_functions(lines, origins))
        output = bc.compile(bc.program.parse(code), False, obj=True)
        # the compiler copies a `//` comment line into the asm as `;//...`; the token stream has no comments
        return '\n'.join(line for line in output.split('\n') if not line.lstrip().startswith(';//'))
    finally:
        bc.codeSegment, bc.heapSegment = saved


class TokCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='tokcorpus')
        for path in glob.glob(os.path.join(BDOS, '*.b')) + glob.glob(os.path.join(BDOS, '*.h')):
            shutil.copy(path, cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def check_source(self, name):
        path = os.path.join(self.folder, name + '.b')
        result = subprocess.run([sys.executable, BC, '--tok', path], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(self.folder, name + '.tok'), 'rb') as handle:
            data = handle.read()
        self.assertEqual(data[:2], b'T\x01')
        self.assertEqual(data[-1], 0)
        tokens = bc_tok.decode(data)
        main_file = name.upper() + '.B'
        self.assertEqual(tokens[0][0], 'FILE')
        self.assertEqual(tokens[1][0], 'LINE')
        if name in PROGRAMS:
            self.assertEqual(tokens[0], ('FILE', main_file))  # a library starts with its own header

        files = {main_file: self.line_count(name + '.b')}
        file_name = main_file
        for kind, value in tokens:
            if kind == 'FILE':
                file_name = value
                if value not in files:
                    files[value] = self.line_count(self.host_name(value))
            elif kind == 'LINE':
                self.assertEqual(value % 10, 0, file_name)
                self.assertTrue(1 <= value // 10 <= files[file_name], '{0} line {1}'.format(file_name, value))
        self.assertIn(main_file, files)
        for header in files:
            self.assertTrue(is_main_part(header, main_file) or header.endswith('.H'), header)

        with open(path, encoding='utf8') as handle:
            source = handle.read()
        expected = object_basm(source, self.folder)
        text, origins = respell(tokens, main_file)
        self.assertEqual(object_basm(text, self.folder, origins), expected)

    def host_name(self, name):
        for candidate in os.listdir(self.folder):
            if candidate.upper() == name:
                return candidate
        self.fail('no file for ' + name)

    def line_count(self, name):
        with open(os.path.join(self.folder, name), encoding='utf8') as handle:
            return len(handle.read().splitlines())

    def test_sources_round_trip(self):
        for name in PROGRAMS + LIBRARIES:
            with self.subTest(source=name):
                self.check_source(name)


if __name__ == '__main__':
    unittest.main()
