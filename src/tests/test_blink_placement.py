"""Unit tests of src/blink.py: `#stack`, `#overlay`, the `.ovr` files and their maps (#367)."""
import contextlib
import io
import os
import unittest
from unittest import mock

import blink
import bof
import test_blink as base

abs16_call = base.abs16_call


def function(w, name, *calls, size=0):
    """A section `name` that calls each symbol, then `size` filler bytes and `ret`."""
    w.sectstat(name)
    w.globl(name)
    for symbol in calls:
        abs16_call(w, symbol)
    w.code(bytes(size) + b'\xb0')


class PlacementTestCase(base.BlinkTestCase):
    # The root without calls: 4 bytes of runtime entry and `ret` of F_main, so it ends at 0x4005.

    def main(self, *calls, needs=(), addrs=(), size=0):
        def build(w):
            for name in needs:
                w.need(name)
            for kind, value in addrs:
                w.addr(kind, value)
            base.main_calls(*calls, size=size)(w)
        self.std(build)

    def overlay(self, module, address, *functions, folder=None):
        """Module `module` at `address`; each function is (name, calls, filler size)."""
        def build(w):
            w.addr(bof.ADDR_OVERLAY, address)
            for name, calls, size in functions:
                function(w, name, *calls, size=size)
        self.obj(module, build, folder)

    def sized_overlay(self, address, size, addrs=()):
        """Overlay UTIL of exactly `size` bytes, called by the root."""
        self.main('util', needs=('UTIL',), addrs=addrs)
        self.overlay('UTIL', address, ('util', (), size - 1))
        return self.resolve()

    def resolve(self):
        return blink.link_program(os.path.join(self.main_dir, 'hello'), lib_dir=self.lib_dir)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = blink.main([os.path.join(self.main_dir, 'hello'), '--lib', self.lib_dir] + list(args))
        return status, out.getvalue(), err.getvalue()

    def read(self, name):
        with open(os.path.join(self.main_dir, name), 'rb') as fh:
            return fh.read()

    def write(self, name, data):
        with open(os.path.join(self.main_dir, name), 'wb') as fh:
            fh.write(data)


class StackTests(PlacementTestCase):

    def stack(self, stack, heap=None, size=0):
        addrs = [(bof.ADDR_STACK, stack)] + ([(bof.ADDR_HEAP, heap)] if heap is not None else [])
        self.main(addrs=addrs, size=size)
        return self.resolve()

    def test_stack_symbol_is_the_address_and_end_stays_the_image_end(self):
        self.main('__stack', '__end', addrs=[(bof.ADDR_STACK, 0xc123)])
        link = self.resolve()
        self.assertOk(link)
        self.assertEqual(link.symbols['__stack'], 0xc123)
        self.assertEqual(link.symbols['__end'], link.code + len(link.image))
        self.assertEqual(link.image[4:7], b'\xa8\xc1\x23')
        self.assertIn('0xc123 label __stack', blink.map_text(link).splitlines())

    def test_stack_symbol_is_undefined_without_the_directive(self):
        self.main('__stack')
        self.assertOneError(self.resolve(), 'undefined symbol __stack', 'module HELLO')

    def test_object_defining_stack_is_a_duplicate(self):
        self.std(lambda w: (base.main_calls()(w), w.globl('__stack')))
        self.assertOneError(self.resolve(), 'duplicate symbol __stack', 'the linker', 'module HELLO')

    def test_two_values_conflict(self):
        self.main(addrs=[(bof.ADDR_STACK, 0xc000), (bof.ADDR_STACK, 0xc100)])
        self.assertOneError(self.resolve(), 'conflicting #stack', 'c000', 'c100', 'module HELLO')

    def test_stack_outside_the_main_module_is_an_error(self):
        self.main(needs=('UTIL',), addrs=[(bof.ADDR_STACK, 0xc000)])
        self.obj('UTIL', lambda w: w.addr(bof.ADDR_STACK, 0xc000))
        self.assertOneError(self.resolve(), '#stack in module UTIL', 'only module HELLO')

    def test_the_main_module_is_the_one_with_f_main(self):
        self.std(lambda w: (w.need('REAL'), w.addr(bof.ADDR_STACK, 0xc000)))
        self.obj('REAL', base.main_calls())
        self.assertOneError(self.resolve(), '#stack in module HELLO', 'only module REAL')

    def test_image_must_end_below_the_stack(self):
        self.assertOk(self.stack(0x4006))
        self.assertOneError(self.stack(0x4005), 'image end 4005 reaches #stack 4005')

    def test_stack_must_be_below_the_heap(self):
        self.assertOk(self.stack(0xc000, 0xc001))
        self.assertOneError(self.stack(0xc000, 0xc000), '#stack c000 is not below #heap c000')
        self.assertOneError(self.stack(0xc001, 0xc000), '#stack c001 is not below #heap c000')


class OverlayLayoutTests(PlacementTestCase):

    def test_root_is_laid_out_without_the_overlay_and_sections_keep_their_order(self):
        self.main('late', 'tail', needs=('UTIL', 'TAIL'))
        self.overlay('UTIL', 0x8000, ('early', (), 1), ('late', ('early',), 0))
        self.obj('TAIL', lambda w: function(w, 'tail'))
        link = self.resolve()
        self.assertOk(link)
        self.assertEqual([s.name for s in link.placed], ['runtime_entry', 'F_main', 'tail'])
        self.assertEqual((link.symbols['tail'], link.end, link.size), (0x400b, 0x400c, 12))
        self.assertEqual((link.symbols['early'], link.symbols['late']), (0x8000, 0x8002))
        overlay, = link.overlays
        self.assertEqual((overlay.name, overlay.address, overlay.size), ('UTIL', 0x8000, 6))

    def test_references_in_both_directions(self):
        self.main('util', needs=('UTIL',))
        self.overlay('UTIL', 0x8000, ('util', ('helper', '__end'), 0))
        link = self.resolve()
        self.assertOk(link)
        self.assertEqual(link.image, b'\x11\xff\x11\xff\xa8\x80\x00\xb0\x00\xb0')
        self.assertEqual(link.overlays[0].image, b'\xa8\x40\x08\xa8\x40\x0a\xb0')

    def test_two_overlays_at_one_address_refer_to_each_other(self):
        self.main('one', needs=('ONE', 'TWO'))
        self.overlay('ONE', 0x8000, ('one', ('two',), 0))
        self.overlay('TWO', 0x8000, ('pad', (), 1), ('two', ('one', 'pad'), 0))
        link = self.resolve()
        self.assertOk(link)
        self.assertEqual([o.name for o in link.overlays], ['ONE', 'TWO'])
        self.assertEqual(link.overlays[0].image, b'\xa8\x80\x02\xb0')
        self.assertEqual(link.overlays[1].image, b'\x00\xb0\xa8\x80\x00\xa8\x80\x00\xb0')

    def test_dead_code_is_dropped_in_an_overlay_and_only_there_used_code_is_kept(self):
        self.main('util', needs=('UTIL',))
        self.overlay('UTIL', 0x8000, ('dead', ('nowhere',), 9), ('util', ('helper',), 0))
        link = self.resolve()
        self.assertOk(link)
        self.assertEqual([s.name for s in link.dropped], ['dead'])
        self.assertIn('helper', [s.name for s in link.placed])
        self.assertEqual(link.symbols['util'], 0x8000)

    def test_same_value_twice_is_not_an_error(self):
        self.main('util', needs=('UTIL',))
        self.obj('UTIL', lambda w: (w.addr(bof.ADDR_OVERLAY, 0x8000), w.addr(bof.ADDR_OVERLAY, 0x8000),
                                    function(w, 'util')))
        self.assertOk(self.resolve())

    def test_relative_jumps_between_areas_are_range_checked(self):
        def jump(address):
            self.main('util', needs=('UTIL',))
            def util(w):
                k = w.extrn('helper')
                w.addr(bof.ADDR_OVERLAY, address)
                w.sectstat('util')
                w.globl('util')
                w.code(bytes((0xa9, k >> 8, k & 0xff)), [(bof.FIX_REL15, 1)])
            self.obj('UTIL', util)
            return self.resolve()
        near = jump(0x8000)
        self.assertOk(near)
        # helper at 0x4008, placeholder 0x8001: 0x4008 - 0x8001 - 1 = -0x3ffa
        self.assertEqual(near.overlays[0].image, b'\xa9\xbf\xfa')
        self.assertOneError(jump(0xc800), 'relative jump to helper out of range', "section 'util' of module UTIL")


class OverlayCheckTests(PlacementTestCase):

    def test_address_below_4000(self):
        self.assertOk(self.sized_overlay(0x4080, 1))
        self.assertOneError(self.sized_overlay(0x3fff, 1), 'module UTIL', '#overlay 3fff is below 4000')

    def test_two_values_in_one_module(self):
        self.main(needs=('UTIL',))
        self.obj('UTIL', lambda w: (w.addr(bof.ADDR_OVERLAY, 0x8000), w.addr(bof.ADDR_OVERLAY, 0xc000)))
        self.assertOneError(self.resolve(), 'conflicting #overlay in module UTIL', '8000', 'c000')

    def test_runtime_cannot_be_an_overlay(self):
        self.std(runtime_extra=lambda w: w.addr(bof.ADDR_OVERLAY, 0x8000))
        self.assertOneError(self.resolve(), 'module RUNTIME cannot be an overlay')

    def test_main_module_cannot_be_an_overlay(self):
        self.main(addrs=[(bof.ADDR_OVERLAY, 0x8000)])
        self.assertOneError(self.resolve(), 'module HELLO cannot be an overlay')

    def test_area_ends_with_the_slot(self):
        for address, room in ((0x8000, 0x4000), (0xb000, 0x1000), (0x7000, 0x1000)):
            with self.subTest(hex(address)):
                self.assertOk(self.sized_overlay(address, room))
                self.assertOneError(self.sized_overlay(address, room + 1), 'overlay UTIL too big',
                                    '%d bytes' % (room + 1), 'at %04x' % address,
                                    'ends at %04x' % (address + room))

    def test_area_in_slot_3_ends_at_the_common_area(self):
        self.assertOk(self.sized_overlay(0xc000, 0x3800))
        self.assertOneError(self.sized_overlay(0xc000, 0x3801), 'overlay UTIL too big', 'ends at f800')
        self.assertOneError(self.sized_overlay(0xf900, 1), 'overlay UTIL too big', 'ends at f800')

    def test_the_last_sector_counts_whole(self):
        self.assertOk(self.sized_overlay(0xbf00, 129))
        self.assertOk(self.sized_overlay(0xbf80, 1))
        self.assertOneError(self.sized_overlay(0xbf81, 1), 'overlay UTIL too big', '1 bytes (1 sectors)',
                            'at bf81', 'ends at c000')

    def test_root_must_end_at_or_below_the_overlay(self):
        # F_main calls util: the root ends at 0x4008
        self.assertOk(self.sized_overlay(0x4008, 1))
        self.assertOneError(self.sized_overlay(0x4007, 1), 'image end 4008 is above overlay UTIL at 4007')

    def test_stack_and_heap_must_be_outside_the_occupied_sectors(self):
        for kind, name in ((bof.ADDR_STACK, '#stack'), (bof.ADDR_HEAP, '#heap')):
            with self.subTest(name):
                self.assertOk(self.sized_overlay(0x8000, 129, [(kind, 0x7fff)]))
                self.assertOk(self.sized_overlay(0x8000, 129, [(kind, 0x8100)]))
                for value in (0x8000, 0x80ff):
                    self.assertOneError(self.sized_overlay(0x8000, 129, [(kind, value)]),
                                        '%s %04x is inside overlay UTIL (8000-80ff)' % (name, value))

    def test_overlay_in_a_rom_link(self):
        self.obj('ROM', lambda w: (w.need('UTIL'), w.sectabs(0, 'rom'), w.code(b'\xb0')))
        self.overlay('UTIL', 0x8000, ('util', (), 0))
        link = blink.link_program(os.path.join(self.main_dir, 'rom'), lib_dir=self.lib_dir, rom=True)
        self.assertOneError(link, 'ROM link', 'module UTIL', '#overlay 8000')


class OverlayFileTests(PlacementTestCase):

    def two_overlays(self):
        self.main('one', 'two', needs=('ONE', 'TWO'), addrs=[(bof.ADDR_STACK, 0xc000)])
        self.overlay('ONE', 0x8000, ('one', (), 1), folder=self.lib_dir)
        self.overlay('TWO', 0x8000, ('two', (), 2))

    def files(self):
        return sorted(n for n in os.listdir(self.main_dir) if not n.endswith('.o'))

    def test_files_and_report(self):
        self.two_overlays()
        status, out, err = self.run_main()
        self.assertEqual((status, err), (0, ''))
        self.assertEqual(out.splitlines(), [
            'blink: hello -> hello.prg, 11 bytes, 4 sections kept, 1 dropped',
            'blink: ONE -> one.ovr, 2 bytes at 8000', 'blink: TWO -> two.ovr, 3 bytes at 8000'])
        self.assertEqual(self.files(), ['hello.prg', 'one.ovr', 'two.ovr'])
        self.assertEqual(self.read('hello.prg'), b'\x11\xff\x11\xff\xa8\x80\x00\xa8\x80\x00\xb0')
        self.assertEqual((self.read('one.ovr'), self.read('two.ovr')), (b'\x00\xb0', b'\x00\x00\xb0'))
        self.assertEqual(os.listdir(self.lib_dir).count('one.ovr'), 0)

    def test_maps(self):
        self.two_overlays()
        folder = os.path.join(self.tmp, 'maps')
        os.mkdir(folder)
        self.assertEqual(self.run_main('--map', os.path.join(folder, 'hello.map'))[0], 0)
        text = {}
        for name in os.listdir(folder):
            with open(os.path.join(folder, name), encoding='utf8') as fh:
                text[name] = fh.read().splitlines()
        self.assertEqual(text, {
            'hello.map': ['; bc81asmc map hello.prg (linked by blink)', '; org 0x4000 end 0x400b',
                          '0x4004 label F_main', '0x400b label __end', '0xc000 label __stack'],
            'one.map': ['; bc81asmc map one.ovr (linked by blink)', '; org 0x8000 end 0x8002',
                        '0x8000 label one'],
            'two.map': ['; bc81asmc map two.ovr (linked by blink)', '; org 0x8000 end 0x8003',
                        '0x8000 label two']})

    def test_overlay_with_nothing_kept_writes_no_file_and_is_not_checked(self):
        self.main(needs=('UTIL',))
        self.overlay('UTIL', 0x4000, ('util', (), 0))
        status, out, err = self.run_main('--map', os.path.join(self.main_dir, 'hello.map'))
        self.assertEqual((status, err), (0, ''))
        self.assertEqual(out.splitlines()[1:], ['blink: UTIL -> no file, 0 bytes at 4000'])
        self.assertEqual(self.files(), ['hello.map', 'hello.prg'])

    def test_failed_link_leaves_old_files_and_creates_none(self):
        self.two_overlays()
        self.overlay('TWO', 0x8000, ('two', (), 0x4000))
        self.write('hello.prg', b'old')
        self.write('one.ovr', b'old')
        status, out, err = self.run_main('--map', os.path.join(self.main_dir, 'hello.map'))
        self.assertEqual((status, out), (1, ''))
        self.assertIn('overlay TWO too big', err)
        self.assertEqual(self.files(), ['hello.prg', 'one.ovr'])
        self.assertEqual((self.read('hello.prg'), self.read('one.ovr')), (b'old', b'old'))

    def test_failed_write_of_a_later_file_leaves_everything_as_it_was(self):
        self.two_overlays()
        self.write('hello.prg', b'old')
        real_open = open

        def failing_open(path, *args, **kwargs):
            if str(path).endswith('two.ovr.tmp'):
                raise OSError('no space')
            return real_open(path, *args, **kwargs)
        with mock.patch('blink.open', failing_open, create=True):
            status, out, err = self.run_main()
        self.assertEqual((status, out), (1, ''))
        self.assertIn('cannot write %s: no space' % os.path.join(self.main_dir, 'two.ovr'), err)
        self.assertEqual(self.files(), ['hello.prg'])
        self.assertEqual(self.read('hello.prg'), b'old')

    def test_folder_with_the_name_of_an_output(self):
        self.two_overlays()
        os.mkdir(os.path.join(self.main_dir, 'two.ovr'))
        status, _, err = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn('two.ovr: it is a folder', err)
        self.assertEqual(self.files(), ['two.ovr'])

    def test_map_option_with_the_name_of_an_overlay_map(self):
        self.two_overlays()
        status, _, err = self.run_main('--map', os.path.join(self.main_dir, 'one.map'))
        self.assertEqual(status, 1)
        self.assertIn('one.map: two output files have this name', err)
        self.assertEqual(self.files(), [])


if __name__ == '__main__':
    unittest.main()
