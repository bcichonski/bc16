import contextlib
import bc818x_isa
from bc64 import bc64_io
from bc64 import bc818x_cpu
from bc64 import bc64_mem


MEMORY_SIZE = 0x10000
TOP_ADDRESS = MEMORY_SIZE - 1
STACK_TOP = TOP_ADDRESS - 1


class MachineProfile:
    def __init__(self, name, cpu, bank_count=None):
        self.name = name
        self.cpu = cpu
        self.bank_count = bank_count  # None for flat 64 KB memory


DEFAULT_MACHINE = 'bc128'
MACHINES = {
    'bc64': MachineProfile('bc64', bc818x_isa.CPU_BC8183),
    'bc64+': MachineProfile('bc64+', bc818x_isa.CPU_BC8186),
    'bc128': MachineProfile('bc128', bc818x_isa.CPU_BC8186, bank_count=8),
}


def get_machine(name):
    try:
        return MACHINES[name]
    except KeyError:
        raise ValueError('unknown machine {0!r} (known: {1})'.format(name, ', '.join(MACHINES))) from None


class Bc64:
    def __init__(self, env, debug, no_floppy=False, random_seed=None, machine=DEFAULT_MACHINE,
                 protect_rom=None, rom_ranges=None, floppy_geometry=None):
        self.profile = get_machine(machine)
        self.instructions_executed = None
        self.io = bc64_io.IOBus()
        if self.profile.bank_count is None:
            self.mem = bc64_mem.MemBus(env, MEMORY_SIZE, rom_protect=protect_rom, rom_ranges=rom_ranges)
        else:
            self.mem = bc64_mem.BankedMemBus(env, self.profile.bank_count,
                                             rom_protect=protect_rom, rom_ranges=rom_ranges)
            for port in bc64_io.MemoryBusPort.FIRST_SLOT:
                self.io.add_device(bc64_io.MemoryBusPort(self.mem, port))
        self.keyboard = bc64_io.TerminalKeyboard(env)
        self.printer = bc64_io.TerminalPrinter(env)
        self.taperecorder = bc64_io.TapeRecorder(env)
        self.clock = bc64_io.Clock(env)
        self.randgen = bc64_io.RandomGenerator(env, random_seed)
        if no_floppy:
            self.floppydrive = bc64_io.NoFloppyDrive()
        else:
            geometry = floppy_geometry or bc64_io.DEFAULT_GEOMETRY
            self.floppydrive = bc64_io.FloppyDriveV1(env, self.mem, *geometry)
        
        self.io.add_device(self.keyboard)
        self.io.add_device(self.printer)
        self.io.add_device(self.taperecorder)
        self.io.add_device(self.clock)
        self.io.add_device(self.randgen)
        self.io.add_device(self.floppydrive)

        self.cpu = bc818x_cpu.Bc818x(self.mem, self.io, debug, STACK_TOP, cpu=self.profile.cpu)

    def write_top_kil(self):
        """Start-up step: 0xffff is ordinary RAM holding KIL, so running off the end of memory halts."""
        bypass = (self.mem.bypass_rom_protection()
                  if hasattr(self.mem, 'bypass_rom_protection') else contextlib.nullcontext())
        with bypass:
            self.mem.write_byte(TOP_ADDRESS, bc818x_isa.TOP_OF_MEMORY_KIL)

    def run(self, max_instructions=None, stop_at=None):
        """Return True on halt, False on reaching stop_at or max_instructions.
        With a limit, instructions_executed holds the count of this run however it ends (None for an unlimited run)."""
        self.instructions_executed = None
        if max_instructions is None and stop_at is None:
            self.cpu.run()
            return True
        cpu = self.cpu
        try:
            return cpu.run_slice(max_instructions, stop_at)
        finally:
            if max_instructions is not None:
                self.instructions_executed = cpu.executed
            cpu.flush_debug()


def import_rom(file, env, mem):
    bypass = mem.bypass_rom_protection() if hasattr(mem, 'bypass_rom_protection') else contextlib.nullcontext()
    with bypass:
        fhandle = env.open_file_to_read(file)
        try:
            i = 0
            byte = env.read_byte(fhandle)
            while len(byte) > 0:
                mem.write_byte(i, ord(byte))
                i += 1
                byte = env.read_byte(fhandle)
        finally:
            env.close_file(fhandle)
