"""The ROM build assembles for the bc8183 (#299)."""
import io
import shutil
import tempfile
import unittest
from unittest import mock

import bcos_rom


class RomCpuTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='test_bcos_rom_cpu_')
        self.addCleanup(shutil.rmtree, self.folder, True)
        bcos_rom.copy_sources(self.folder)

    def test_every_obj_command_carries_cpu_bc8183(self):
        commands = []

        def fake_run(build, command):
            commands.append(command)
            return '--obj' in command
        with mock.patch.object(bcos_rom, '_run', fake_run):
            bcos_rom.build(self.folder)
        objs = [c for c in commands if '--obj' in c]
        self.assertEqual(len(objs), len(bcos_rom.source_paths(self.folder)))
        self.assertGreater(len(objs), 1)
        for command in objs:
            self.assertIn('--obj', command)
            i = command.index('--cpu')
            self.assertEqual(command[i + 1], 'bc8183')

    def test_flat_assembly_is_called_with_bc8183(self):
        calls = []
        real = bcos_rom.assemble_flat

        def spy(text, path):
            import bc81asmc
            original = bc81asmc.assemble_text
            def wrapped(*args, **kwargs):
                calls.append(kwargs.get('cpu'))
                return original(*args, **kwargs)
            with mock.patch.object(bc81asmc, 'assemble_text', wrapped):
                return real(text, path)
        with mock.patch.object(bcos_rom, 'assemble_flat', spy):
            result = bcos_rom.build(self.folder)
        self.assertTrue(result.ok, result.messages)
        self.assertEqual(calls, ['bc8183'])


if __name__ == '__main__':
    unittest.main()
