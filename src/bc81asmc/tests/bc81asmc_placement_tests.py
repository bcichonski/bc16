"""Placement directives in flat and object assembly."""
from tests.bc81asmc_addr_directives_tests import AddrCase, BODY


class PlacementTests(AddrCase):
    def test_address_order_and_repeats(self):
        text = ("#stack 0XC123 ; initial head\n#code 4000\n#overlay 8000\n"
                "nop\n#heap 0xf000\n#stack 0xc123\n#overlay 0x8100\n")
        self.assertEqual(self.addr_records(text),
                         [(3, 0xc123), (0, 0x4000), (4, 0x8000),
                          (1, 0xf000), (3, 0xc123), (4, 0x8100)])

    def test_flat_ignores_both(self):
        plain = self.assemble(BODY)
        placed = self.assemble("#stack 0xc123\n#overlay 0x8000\n" + BODY)
        self.assertEqual(placed.startaddr, plain.startaddr)
        self.assertEqual(placed.label_addresses, plain.label_addresses)
        self.assertEqual(bytes(placed.bytes), bytes(plain.bytes))

    def test_malformed_like_heap_in_both_modes(self):
        for obj in (False, True):
            for operand in ('', ' 0xzz', ' 1 2', ' 0x10000'):
                line = 'nop\n  #heap' + operand + '\nkil\n'
                heap = self.raises(line, obj)[0]
                for name in ('stack', 'overlay'):
                    with self.subTest(obj=obj, operand=operand, name=name):
                        diag = self.raises(line.replace('heap', name), obj)[0]
                        self.assertEqual((diag.line, diag.column), (2, 3))
                        self.assertEqual(diag.message, heap.message.replace('heap', name))
