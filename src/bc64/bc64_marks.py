"""Opt-in stack measurements for one session on the bc128 disc layout (#304, D24).

All pointers in the JSON record are absolute. For bdos calls keep only the
entry/minimum pair with the largest difference, and the highest head across
all calls. Images are identified by their exclusive end and unsigned CRC-32.
"""
from dataclasses import asdict, dataclass
from zlib import crc32

import bc818x_isa as isa
from bc64.bc64_machine import STACK_TOP


# The bc128 memory map (D24) and the bcOS metacall ABI (bdosha.basm).
BDOS = 0x0280            # the kernel, in bank 7
PROGRAM = 0x4000         # below it: the kernel, its variable stack and data
COMMON = 0xf800          # the common area: CPU stack, bdio data and com_call
CPU_STACK_TOP = 0xf9ff   # the CPU stack of bdos and programs
OS_METACALL = 0x0008
BDOS_FUNCTION = 0x37


@dataclass
class _Window:
    entry_sssi: int
    min_sssi: int


@dataclass
class _Program(_Window):
    min_sssi_without_bdos: int
    image: dict | None = None


class StackMarks:
    def __init__(self, cpu):
        self.cpu = cpu
        self.min_sssi = STACK_TOP
        self.bdos = None
        self.windows = []
        self.programs = []
        self.call_count = 0
        self.deepest_call = None
        self.call_max_head = None

        for opcode, observe in ((isa.OP_PSH, self._push), (isa.OP_CAL, self._call),
                                (isa.OP_RET, self._return)):
            for low in range(16):
                self._wrap(opcode << 4 | low, observe)
        self._wrap(isa.OP_EXT << 4 | isa.EXT_FRAME_XSXI, self._head)

    def _wrap(self, byte, observe):
        cpu = self.cpu
        original = cpu.handlers[byte]
        cells = cpu.cells

        def measured():
            original()
            if not cpu.kill:
                observe(cells[isa.REG_SS] << 8 | cells[isa.REG_SI])

        cpu.handlers[byte] = measured

    def _push(self, sp):
        if sp < self.min_sssi:
            self.min_sssi = sp
        if not self.windows:
            if self.bdos and sp < self.bdos['min_sssi']:
                self.bdos['min_sssi'] = sp
            return
        for window in self.windows:
            if sp < window.min_sssi:
                window.min_sssi = sp
        current = self.windows[-1]
        if isinstance(current, _Program) and sp < current.min_sssi_without_bdos:
            current.min_sssi_without_bdos = sp

    def _call(self, sp):
        cells = self.cpu.cells
        target = cells[isa.REG_PC]
        if target == PROGRAM and self.bdos:
            program = _Program(sp, sp, sp)
            self.programs.append(program)
            self.windows.append(program)
        elif (target == OS_METACALL and cells[isa.REG_F] == BDOS_FUNCTION
              and not self._relayed(sp)):
            self.call_count += 1
            self.windows.append(_Window(sp, sp))
        self._push(sp)

    def _relayed(self, sp):
        """True for com_call's repeat of a bdos call in bank 7: the call is already counted."""
        mem = self.cpu.mem
        return (mem[sp + 2] << 8 | mem[sp + 3]) >= COMMON

    def _return(self, sp):
        # com_fatal restores SS:SI before RET, escaping several windows at once.
        while self.windows and sp > self.windows[-1].entry_sssi:
            self._close()

    def _close(self):
        window = self.windows.pop()
        if isinstance(window, _Program):
            return
        best = self.deepest_call
        if best is None or window.entry_sssi - window.min_sssi > best.entry_sssi - best.min_sssi:
            self.deepest_call = window

    def _image(self, start, end):
        return {'end': end, 'crc32': crc32(self.cpu.mem[start:end])}

    def _head(self, sp):
        cells = self.cpu.cells
        # Recover the instruction address after E6 advances PC by two.
        pc = (cells[isa.REG_PC] - 2) & 0xffff
        if self.cpu.mem[(pc + 1) & 0xffff] >> 4 != isa.FRAME_XSXI_SET:
            return
        head = cells[isa.REG_XS] << 8 | cells[isa.REG_XI]
        if self.bdos is None:
            if not BDOS <= pc < PROGRAM or head >= PROGRAM:
                return
            self.bdos = dict(image=self._image(BDOS, head), entry_sssi=sp,
                             min_sssi=sp, max_head=head)
        if head < PROGRAM:  # Include overflows into bdos's data.
            self.bdos['max_head'] = max(self.bdos['max_head'], head)
            if self.windows and not isinstance(self.windows[-1], _Program):
                if self.call_max_head is None or head > self.call_max_head:
                    self.call_max_head = head
        elif self.windows:
            program = self.windows[-1]
            if isinstance(program, _Program) and program.image is None:
                program.image = self._image(PROGRAM, head)

    def finish(self):
        """Close even interrupted windows and return the JSON-ready session."""
        while self.windows:
            self._close()
        return dict(min_sssi=self.min_sssi, bdos=self.bdos,
                    programs=[asdict(program) for program in self.programs],
                    calls=dict(count=self.call_count, max_head=self.call_max_head,
                               deepest=asdict(self.deepest_call) if self.deepest_call else None))
