import bc8183_isa
from bc64 import bc64_io
from bc64 import bc8183_cpu
from bc64 import bc64_mem


MEMORY_SIZE = 0x10000
TOP_ADDRESS = MEMORY_SIZE - 1
STACK_TOP = TOP_ADDRESS - 1

class Bc64:
    def __init__(self, env, debug, no_floppy=False, random_seed=None):
        self.mem = bc64_mem.MemBus(env, MEMORY_SIZE)
        self.keyboard = bc64_io.TerminalKeyboard(env)
        self.printer = bc64_io.TerminalPrinter(env)
        self.taperecorder = bc64_io.TapeRecorder(env)
        self.clock = bc64_io.Clock(env)
        self.randgen = bc64_io.RandomGenerator(env, random_seed)
        if no_floppy:
            self.floppydrive = bc64_io.NoFloppyDrive()
        else:
            self.floppydrive = bc64_io.FloppyDriveV1(env, self.mem)
        
        self.io = bc64_io.IOBus()
        self.io.add_device(self.keyboard)
        self.io.add_device(self.printer)
        self.io.add_device(self.taperecorder)
        self.io.add_device(self.clock)
        self.io.add_device(self.randgen)
        self.io.add_device(self.floppydrive)

        self.cpu = bc8183_cpu.Bc8183(self.mem, self.io, debug, STACK_TOP)

    def write_top_kil(self):
        """Start-up step: 0xffff is ordinary RAM holding KIL, so running off the end of memory halts."""
        self.mem.write_byte(TOP_ADDRESS, bc8183_isa.TOP_OF_MEMORY_KIL)

    def run(self, max_instructions=None):
        """Run until KIL. Returns True on KIL, False when max_instructions was reached first."""
        if max_instructions is None:
            self.cpu.run()
            return True
        cpu = self.cpu
        count = 0
        try:
            cpu.inc_pc(0)
            cpu.print_context()
            while not cpu.kill:
                if count >= max_instructions:
                    return False
                cpu.run_next_opcode()
                count += 1
            cpu.print_debug(f"====================== KILL at {cpu.pc.get():04x}")
            return True
        finally:
            cpu.flush_debug()


def import_rom(file, env, mem):
    fhandle = env.open_file_to_read(file)
    i = 0
    byte = env.read_byte(fhandle)
    while len(byte) > 0:
        mem.write_byte(i, ord(byte))
        i += 1
        byte = env.read_byte(fhandle)
    env.close_file(fhandle)
