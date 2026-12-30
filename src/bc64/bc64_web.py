"""Browser-side BC64 machine: runs in slices and stops when it needs a key.

Pure Python, stdlib only (no browser imports), so it runs under Pyodide and on
CPython. The blocking keyboard read becomes a resumable wait: when no key is
queued the environment raises NeedInput, the machine rewinds PC to the IN and
returns ("wait", output); once keys are typed the IN simply re-executes.
Only the keyboard may defer host input (design decision E19).
"""
import bc818x_isa
from bc64 import bc64_env
from bc64 import bc64_machine
from bc64 import bc818x_cpu
from bc64 import bc818x_disasm

BDIO_CMDPROMPTADDR = 0x0dd2   # shell command-line buffer of the legacy discs
BDOS128_CMDPROMPTADDR = 0xfa52   # the same buffer on a bc128 disc (common area)

STATUS_RUNNING = "running"
STATUS_HALTED = "halted"
STATUS_WAIT = "wait"
STATUS_STOPPED = "stopped"

_CR = 0x0d
_LF = 0x0a
_BS = 0x08
_DEL = 0x7f
_TAB = 0x09
_ESC = 0x1b
_BEL = 0x07
_STRING_INTRODUCERS = b"]PX^_"


class NeedInput(BaseException):
    """Raised by WebEnvironment.get_char when no key is queued.

    A BaseException so that the CPU's `except Exception` (stack dump + re-raise)
    lets it pass silently.
    """


class WebEnvironment(bc64_env.Environment):
    """Host layer of the web machine: type-ahead queue in, output buffer out."""
    media_prompts = False

    def __init__(self):
        super().__init__(False)
        self.keys = bytearray()
        self.output = bytearray()

    def log(self, msg):
        pass

    def get_string(self, prompt):
        raise AssertionError("get_string must not be reached in host mode: " + prompt)

    def get_char(self):
        if not self.keys:
            raise NeedInput()
        return chr(self.keys.pop(0))

    def write_char(self, byte):
        self.output.append(byte & 0xff)


class MediaNotAllowed(RuntimeError):
    """A disc or tape change was requested while the machine is not at a prompt."""


def parse_map(text):
    """Symbol map text (`0xADDR label NAME` lines, bcos.map) -> {name: address}."""
    symbols = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] == "label":
            symbols[parts[2]] = int(parts[0], 16)
    return symbols


def _read_labels(path, labels):
    """The addresses of `labels` in a map file, in order; a missing label is named in the error."""
    with open(path, "r", encoding="ascii") as f:
        symbols = parse_map(f.read())
    result = []
    for label in labels:
        if label not in symbols:
            raise ValueError("label {} not found in {}".format(label, path))
        result.append(symbols[label])
    return tuple(result)


def read_map_addresses(path):
    """The two bcOS addresses the web machine needs, read from a bcos.map file.

    Returns (readstr_loop, promptbuf); a missing label is named in the error.
    """
    return _read_labels(path, ("readstr_loop", "var_promptbuf"))


def read_page0_address(path):
    """READSTR's keyboard loop in bdos's page 0 (bdos7.map), where the bc128 shell waits for its line."""
    return _read_labels(path, ("readstr_loop",))[0]


class WebMachine:
    def __init__(self, rom=None, readstr_loop=None, promptbuf=None,
                 disk_a=None, disk_b=None, tape=None, random_seed=None,
                 machine=bc64_machine.DEFAULT_MACHINE, page0_readstr_loop=None):
        if readstr_loop is None or promptbuf is None:
            raise ValueError("readstr_loop and promptbuf addresses are required")
        self.env = WebEnvironment()
        self.computer = bc64_machine.Bc64(self.env, False, False, random_seed, machine)
        if rom is not None:
            bc64_machine.import_rom(rom, self.env, self.computer.mem)
        self.computer.write_top_kil()
        self.readstr_loop = readstr_loop
        self.promptbuf = promptbuf
        self.page0_readstr_loop = page0_readstr_loop   # None: bc128 shell prompts are not seen
        self.shell_buffer = BDIO_CMDPROMPTADDR
        drive = self.computer.floppydrive
        if disk_a is not None:
            drive.insert('A', disk_a)
        if disk_b is not None:
            drive.insert('B', disk_b)
        if tape is not None:
            self.computer.taperecorder.insert(tape)
        self.status = None
        self._halted = False
        self._cr_pending = False

    def inspect_cpu(self):
        """Return a JSON-ready snapshot of the CPU and the instruction at PC."""
        cpu = self.computer.cpu
        registers = {name: cpu.regs[number].get()
                     for name, number in bc818x_isa.registers_of(cpu.cpu_name).items()}
        # Writing F can leave it different from the bits tested by jumps.
        flags = {"Z": cpu.f.zero.get(), "C": cpu.f.carry.get(),
                 "N": cpu.f.negative.get(), "O": cpu.f.overflow.get()}
        pc = registers["pc"]
        instruction = bc818x_disasm.decode(cpu.membus.mem, pc, cpu.cpu_name)
        return {
            "cpu": cpu.cpu_name,
            "registers": registers,
            "flags": flags,
            "instruction": {"address": pc, "bytes": list(instruction.bytes),
                            "text": instruction.text, "decoded": instruction.decoded},
        }

    def drain(self):
        out = bytes(self.env.output)
        self.env.output.clear()
        return out

    def step(self, n, stop_at=None):
        """Run up to n steps, stopping if a completed step lands on stop_at."""
        self.status = None  # a rejected or failing call must not keep an old wait
        if n < 1:
            raise ValueError("n must be at least 1")
        if stop_at is not None:
            bc818x_cpu.check_stop_address(stop_at)
        if self._halted:
            self.status = STATUS_HALTED
            return (STATUS_HALTED, self.drain())
        try:
            halted = self.computer.run(n) if stop_at is None else self.computer.run(n, stop_at)
        except NeedInput:
            self._rewind_to_in()
            self.status = STATUS_WAIT
            return (STATUS_WAIT, self.drain())
        if halted:
            self._halted = True
            self.status = STATUS_HALTED
        elif stop_at is not None and self.computer.cpu.pc.get() == stop_at:
            self.status = STATUS_STOPPED
        else:
            self.status = STATUS_RUNNING
        return (self.status, self.drain())

    def _rewind_to_in(self):
        cpu = self.computer.cpu
        mem = cpu.membus
        pc = cpu.pc.get()
        opcode = mem.read_byte((pc - 1) & 0xffff)
        port = None
        if (opcode >> 4) == bc818x_isa.OP_IN:
            operand = mem.read_byte(pc)
            if opcode & bc818x_isa.IN_REGISTER == bc818x_isa.IN_REGISTER:
                port = cpu.regs[operand & 0xf].get()
            else:
                port = operand & 0xf
        if port != 0:
            raise RuntimeError(
                "NeedInput raised outside a keyboard IN at PC=0x{:04x}".format(pc))
        cpu.inc_pc(-1)

    def at_prompt(self):
        """"shell", "monitor" or None: is the machine waiting at a command prompt?

        Only true when the last step was "wait", PC is at a READSTR loop and the
        buffer saved by READSTR (DS:DI pushed on entry) is that loop's command
        buffer: in bcOS the monitor's or the legacy shell's, in page 0 of bank 7
        the bc128 shell's.
        """
        if self.status != STATUS_WAIT:
            return None
        cpu = self.computer.cpu
        pc = cpu.pc.get()
        prompts = {}
        if pc == self.readstr_loop:
            prompts = {self.promptbuf: "monitor", self.shell_buffer: "shell"}
        if pc == self.page0_readstr_loop:
            prompts[BDOS128_CMDPROMPTADDR] = "shell"
        if not prompts:
            return None
        sp = (cpu.ss.get() << 8) | cpu.si.get()
        if sp + 6 > 0xffff:
            return None
        mem = cpu.membus
        push = cpu.STACKFRAME_TYPE_PUSH
        if mem.read_byte(sp + 5) != push or mem.read_byte(sp + 3) != push:
            return None
        buf = (mem.read_byte(sp + 6) << 8) | mem.read_byte(sp + 4)
        return prompts.get(buf)

    def insert_disc(self, drive, path):
        """Insert (None = eject) a disc image; only allowed at a prompt."""
        self._require_prompt("disc")
        self.computer.floppydrive.insert(drive, path)

    def insert_tape(self, path):
        """Insert (None = eject) a cassette; only allowed at a prompt."""
        self._require_prompt("tape")
        self.computer.taperecorder.insert(path)

    def _require_prompt(self, what):
        if self.at_prompt() is None:
            raise MediaNotAllowed(
                "{} change only allowed at the shell or monitor prompt".format(what))

    def type_keys(self, data):
        out = self.env.keys
        data = bytes(data)
        i = 0
        size = len(data)
        while i < size:
            b = data[i]
            i += 1
            if b == _ESC:
                i = self._skip_escape(data, i)
                self._cr_pending = False
                continue
            if b == _CR:
                out.append(_CR)
                self._cr_pending = True
                continue
            if b == _LF:
                if not self._cr_pending:
                    out.append(_CR)
                self._cr_pending = False
                continue
            self._cr_pending = False
            if b == _DEL or b == _BS:
                out.append(_BS)
            elif b == _TAB or 0x20 <= b <= 0x7e:
                out.append(b)

    @staticmethod
    def _skip_escape(data, i):
        """i is just past an ESC; returns the index after the whole sequence."""
        size = len(data)
        if i >= size:
            return i
        c = data[i]
        i += 1
        if c == 0x5b:  # CSI
            while i < size and 0x20 <= data[i] <= 0x3f:
                i += 1
            if i < size and 0x40 <= data[i] <= 0x7e:
                i += 1  # the final byte; anything else is not part of the sequence
            return i
        if c == 0x4f:  # SS3
            return min(i + 1, size)
        if c in _STRING_INTRODUCERS:
            while i < size:
                if data[i] == _BEL:
                    return i + 1
                if data[i] == _ESC and i + 1 < size and data[i + 1] == 0x5c:
                    return i + 2
                i += 1
            return size
        return i
