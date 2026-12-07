"""`bc --ir` on the real programs and libraries (#131 AC1): for every source of the bdos corpus, the `.ir` expanded by
`bc_ir.expand` and assembled with `bc81asmc --obj` under the source's module name gives the same `.o` bytes as
`bc --obj`. The sources run in parallel (threads around the subprocesses)."""
import concurrent.futures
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
ASMC = os.path.normpath(os.path.join(HERE, '..', '..', 'bc81asmc', 'bc81asmc.py'))
BDOS = os.path.normpath(os.path.join(HERE, '..', '..', 'bdos'))
if BC_DIR not in sys.path:
    sys.path.append(BC_DIR)

import bc_ir

PROGRAMS = ['helloworld', 'ls', 'cp', 'rm', 'cha', 'cat', 'texted']
LIBRARIES = ['std', 'stdio', 'strings', 'stdmem', 'bdostls', 'bdosargs', 'bdosh', 'bdioh', 'bdio', 'random']


def run(args):
    return subprocess.run([sys.executable] + args, stdin=subprocess.DEVNULL, capture_output=True, text=True)


def compare_source(folder, name):
    """(None, None) when `bc --obj` and the expanded `bc --ir` give the same .o of folder/name.b, else
    (what failed, detail). Each source works in its own subfolder, so sources can run at the same time."""
    work = os.path.join(folder, name)
    os.mkdir(work)
    for path in glob.glob(os.path.join(folder, '*.b')) + glob.glob(os.path.join(folder, '*.h')):
        shutil.copy(path, work)
    source = os.path.join(work, name + '.b')
    result = run([BC, '--obj', source])
    if result.returncode != 0:
        return 'bc --obj', result.stderr
    result = run([BC, '--ir', source])
    if result.returncode != 0:
        return 'bc --ir', result.stderr
    with open(os.path.join(work, name + '.ir'), 'rb') as handle:
        text = bc_ir.expand(handle.read(), name + '.ir')
    expanded = os.path.join(work, 'x')
    os.mkdir(expanded)
    with open(os.path.join(expanded, name + '.basm'), 'w', encoding='utf-8') as handle:
        handle.write(text)
    result = run([ASMC, '--obj', os.path.join(expanded, name + '.basm')])
    if result.returncode != 0:
        return 'bc81asmc --obj', result.stdout + result.stderr
    with open(os.path.join(work, name + '.o'), 'rb') as handle:
        expected = handle.read()
    with open(os.path.join(expanded, name + '.o'), 'rb') as handle:
        actual = handle.read()
    if actual != expected:
        return '.o differs', '{0} bytes expanded, {1} bytes bc --obj'.format(len(actual), len(expected))
    return None, None


class IrCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='ircorpus')
        for path in glob.glob(os.path.join(BDOS, '*.b')) + glob.glob(os.path.join(BDOS, '*.h')):
            shutil.copy(path, cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_expanded_ir_assembles_to_the_obj_bytes(self):
        names = PROGRAMS + LIBRARIES
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            results = list(pool.map(lambda name: compare_source(self.folder, name), names))
        for name, (failure, detail) in zip(names, results):
            with self.subTest(source=name):
                self.assertIsNone(failure, detail)


if __name__ == '__main__':
    unittest.main()
