import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
RUNTIME = os.path.join(SRC, 'bc', 'runtime.basm')
RDR_H = os.path.join(SRC, 'bcc64', 'rdr.h')


def rdr_maxline():
    '''RDR_MAXLINE from the BC64 reader header: the most characters of one line, line end not counted.'''
    with open(RDR_H, encoding='utf-8') as f:
        match = re.search(r'^\s*#define\s+RDR_MAXLINE\s+(\d+)\b', f.read(), re.MULTILINE)
    if match is None:
        raise AssertionError('RDR_MAXLINE not found in ' + RDR_H)
    return int(match.group(1))


class RuntimeLineLengthTests(unittest.TestCase):
    def test_every_runtime_line_fits_the_basm_reader(self):
        '''BASM on the BC64 assembles runtime.basm; its reader rejects a longer line ("line too long").'''
        limit = rdr_maxline()
        with open(RUNTIME, encoding='utf-8', newline='') as f:
            lines = re.split(r'\r\n|\r|\n', f.read())
        too_long = [(number, len(line)) for number, line in enumerate(lines, 1) if len(line) > limit]
        self.assertEqual(too_long, [], 'runtime.basm lines longer than RDR_MAXLINE = %d' % limit)


if __name__ == '__main__':
    unittest.main()
