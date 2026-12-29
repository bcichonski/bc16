import contextlib
import io
import unittest

from bc64 import bc818x_cpu
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem

KIL = 0xff


class PortDevice:
    """Mock device on one port: reads return its tag, writes are recorded."""

    def __init__(self, io_port, tag=None):
        self.io_port = io_port
        self.tag = io_port if tag is None else tag
        self.written = []

    def read_byte(self):
        return self.tag

    def write_byte(self, val):
        self.written.append(val)


class IOBusPortTests(unittest.TestCase):
    def test_each_of_the_16_ports_selects_its_device(self):
        #given
        bus = bc64_io.IOBus()
        devices = [PortDevice(port) for port in range(16)]
        for device in devices:
            bus.add_device(device)
        #when / then
        for port in range(16):
            self.assertEqual(bus.read_byte(port), port)
            bus.write_byte(port, 0x40 + port)
        for port, device in enumerate(devices):
            self.assertEqual(device.written, [0x40 + port])

    def test_adding_a_device_again_replaces_the_earlier_one(self):
        #given
        bus = bc64_io.IOBus()
        first = PortDevice(0x5, tag=0x11)
        second = PortDevice(0x5, tag=0x22)
        bus.add_device(first)
        #when
        bus.add_device(second)
        bus.write_byte(0x5, 0x7)
        #then
        self.assertEqual(bus.read_byte(0x5), 0x22)
        self.assertEqual(second.written, [0x7])
        self.assertEqual(first.written, [])

    def test_unmapped_ports_raise_KeyError_with_the_port(self):
        #given
        bus = bc64_io.IOBus()
        bus.add_device(PortDevice(0x0))
        #when / then
        for port in (1, 15, 16, 255, 0x1234, 0xffff, -1):
            with self.subTest(port=port):
                with self.assertRaises(KeyError) as read:
                    bus.read_byte(port)
                self.assertEqual(read.exception.args, (port,))
                with self.assertRaises(KeyError) as write:
                    bus.write_byte(port, 0)
                self.assertEqual(write.exception.args, (port,))

    def test_port_outside_0_to_15_is_refused_when_added(self):
        #given
        bus = bc64_io.IOBus()
        #when / then
        for port in (16, 255, -1):
            with self.subTest(port=port):
                with self.assertRaises(ValueError):
                    bus.add_device(PortDevice(port))

    def test_KeyError_raised_inside_a_device_passes_through(self):
        #given
        class FailingDevice(PortDevice):
            def read_byte(self):
                raise KeyError('inside device')
        bus = bc64_io.IOBus()
        bus.add_device(FailingDevice(0x3))
        #when / then
        with self.assertRaises(KeyError) as raised:
            bus.read_byte(0x3)
        self.assertEqual(raised.exception.args, ('inside device',))


class IOBusForeignPortStopTests(unittest.TestCase):
    def test_unmapped_port_on_bc8183_propagates_and_is_no_foreign_register_stop(self):
        #given: IN A, #p (operand 1p: register 1 is A on bc8183) ; KIL, on an empty bus, for the unmapped ports 2, 3, 6 and 7
        for port in (2, 3, 6, 7):
            with self.subTest(port=port):
                env = bc64_env.Environment(False)
                mem = bc64_mem.MemBus(env, 0x400)
                for i, b in enumerate([0xc0, 0x10 | port, KIL]):
                    mem.write_byte(i, b)
                cpu = bc818x_cpu.Bc818x(mem, bc64_io.IOBus(), False, 0x3ff)
                cpu.inc_pc(0)
                #when / then
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(KeyError) as raised:
                        cpu.run_next_opcode()
                self.assertEqual(raised.exception.args, (port,))
                self.assertFalse(cpu.kill)
