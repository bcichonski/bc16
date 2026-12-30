import sys
from collections import UserDict
from functools import partial
import bc818x_isa
from bc64 import bc64_mem
# The CPU works on plain ints: `Bc818x.cells[REG_x]` is the value of a register (#303).
from bc818x_isa import (REG_A, REG_CI, REG_CS, REG_DI, REG_DS, REG_EI, REG_ES, REG_F, REG_PC, REG_SI, REG_SS,
                        REG_XI, REG_XS)
# bc818x cpu version 1.6 (20261228): bc8186 block instructions cpl, cpr and fil (#302)
# bc818x cpu version 1.5 (20261222): a bus refusal (MemoryAccessError) stops the CPU cleanly (#63)
# bc818x cpu version 1.4 (20261221): bc8186 registers, pairs and frame instructions; a bc8183 stops cleanly on a
# bc8186 register or pair (#215)
# bc818x cpu version 1.3 (20261221): CPU feature sets and the form guard, clean stop on an unknown 5F code (#299)
# The flag bits are one int (#303), kept in the list `cells` one past the last register number a nibble can
# name, next to the value of F but apart from it: a write to F changes F only, not what a condition tests.
FLAG_BITS = REG_PC + 1
ZERO_FLAG = 1 << bc818x_isa.FLAG_ZERO
CARRY_FLAG = 1 << bc818x_isa.FLAG_CARRY
NEGATIVE_FLAG = 1 << bc818x_isa.FLAG_NEGATIVE
OVERFLOW_FLAG = 1 << bc818x_isa.FLAG_OVERFLOW
# What an update keeps: of Z and N only, or of all four condition flags.
KEPT_BY_ZN = ~(ZERO_FLAG | NEGATIVE_FLAG)
KEPT_BY_ZCNO = ~(ZERO_FLAG | CARRY_FLAG | NEGATIVE_FLAG | OVERFLOW_FLAG)
# Z and N of every value an 8-bit register can hold.
ZN_FLAGS = tuple(ZERO_FLAG if val == 0 else NEGATIVE_FLAG if val & 0x80 else 0 for val in range(0x100))


def check_stop_address(address):
    if type(address) is not int or not 0 <= address <= 0xffff:
        raise ValueError("stop address must be an integer from 0 to 0xffff")


def hi(b):
    return (b >> 4) & 0xf


def lo(b):
    return b & 0xf


class Register:
    """A view of one int: position `index` of the list `cells` (#303).

    The registers of a CPU are views of `Bc818x.cells`, for tests, tools and the web machine; the CPU
    itself uses the ints. A register made without `cells` owns a list of its own."""

    def __init__(self, max_value, curr_value=0, cells=None, index=0):
        self.cells = [0] if cells is None else cells
        self.index = index
        self.max_value = max_value
        self.val = curr_value if curr_value is not None else 0

    @property
    def val(self):
        return self.cells[self.index]

    @val.setter
    def val(self, val):
        self.cells[self.index] = val

    def set(self, val):
        while(val < 0):
            val += self.max_value + 1
        self.cells[self.index] = val & self.max_value

    def get(self):
        return self.cells[self.index]

    def inc(self, val):
        self.set(self.cells[self.index] + val)


class ForeignRegisterError(Exception):
    """A pair number that this CPU does not have (raised on the miss path of `get_addr`, #215)."""

    def __init__(self, kind, name, cpu, index=False):
        super().__init__(kind, name, cpu, index)
        self.kind = kind
        self.name = name
        self.cpu = cpu
        self.index = index      # named by its index register's number (a pair field 2 or 3 for bc8186)


class FrameOperandError(Exception):
    """A bc8186 frame (#215) or block (#302) instruction has an operand byte it does not accept."""

    def __init__(self, byte):
        super().__init__(byte)
        self.byte = byte


class FlagBit(Register):
    """A view of one bit of the flag int `cells[index]` (#303): a one-bit register."""

    def __init__(self, bit, cells, index):
        self.bit = bit
        self.cells = cells
        self.index = index
        self.max_value = 0x1

    @property
    def val(self):
        return (self.cells[self.index] >> self.bit) & 1

    @val.setter
    def val(self, val):
        self.set(val)

    def set(self, val):
        cells = self.cells
        cells[self.index] = cells[self.index] & ~(1 << self.bit) | (val & 1) << self.bit

    def get(self):
        return self.val

    def inc(self, val):
        self.set(self.val + val)


class FlagsRegister(Register):
    """A view of F and of the flag bits, two ints in the list `cells` (#303).

    `get` and `set` read and write the value of F. `get_flag` reads the flag bits; `set_flag` changes one bit
    and replaces F with the bits. The CPU's F is a view of `Bc818x.cells`; a flags register made without
    `cells` (the tape recorder) owns a list of its own."""
    ZERO = bc818x_isa.FLAG_ZERO
    CARRY = bc818x_isa.FLAG_CARRY
    NEGATIVE = bc818x_isa.FLAG_NEGATIVE
    OVERFLOW = bc818x_isa.FLAG_OVERFLOW
    B0 = 0x0
    B1 = 0x1
    B2 = 0x2
    B3 = 0x3
    B4 = 0x4
    B5 = 0x5
    B6 = 0x6
    B7 = 0x7

    def __init__(self, max_value, cells=None, index=0, bits_index=1):
        cells = [0, 0] if cells is None else cells
        self.bits_index = bits_index
        cells[bits_index] = ZERO_FLAG       # Z is set after reset
        super().__init__(max_value, ZERO_FLAG, cells, index)
        self.flags = {bit: FlagBit(bit, cells, bits_index) for bit in (
            FlagsRegister.ZERO, FlagsRegister.CARRY, FlagsRegister.NEGATIVE, FlagsRegister.OVERFLOW,
            FlagsRegister.B4, FlagsRegister.B5, FlagsRegister.B6, FlagsRegister.B7)}
        self.zero, self.carry, self.negative, self.overflow, self.b4, self.b5, self.b6, self.b7 = \
            self.flags.values()

    def set_flag(self, flag, val):
        # F is replaced by the flag bits, so a value written with set() keeps only until the next set_flag.
        self.flags[flag].set(int(val))
        self.cells[self.index] = self.cells[self.bits_index] & self.max_value

    def get_flag(self, flag):
        return bool(self.flags[flag].get())


class InstructionTable(UserDict):
    """`Bc818x.instructions`: opcode nibble -> handler, the 16-entry view of the active decode table (#303).

    Assigning an entry puts that handler on all 16 first bytes of the nibble in `handlers`."""

    def __init__(self, instructions, handlers):
        super().__init__()
        self.data.update(instructions)      # not through __setitem__: `handlers` is filled already
        self.handlers = handlers

    def __setitem__(self, nibble, handler):
        super().__setitem__(nibble, handler)
        first = nibble << 4
        self.handlers[first:first + 0x10] = [handler] * 0x10


class BusData:
    """Loads and stores of the CPU on a bus that is not the 64 KB `MemBus` (`Bc818x.bind_memory`, #303)."""

    def __init__(self, membus, cpu=None):
        self.membus = membus
        self.cpu = cpu
        self._write_for_cpu = (
            membus.write_byte_for_cpu
            if isinstance(membus, bc64_mem.MemBus) and membus.rom_protect is not None
            else None
        )

    def __getitem__(self, addr):
        return self.membus.read_byte(addr)

    def __setitem__(self, addr, val):
        if self._write_for_cpu is not None:
            self._write_for_cpu(addr, val, self.cpu)
        else:
            self.membus.write_byte(addr, val)


class BusWriteData:
    """Loads straight from the 64 KB `MemBus` bytearray; stores go through `write_byte_for_cpu` (ROM protection)."""

    def __init__(self, membus, cpu):
        self.membus = membus
        self.mem = membus.mem
        self.cpu = cpu

    def __getitem__(self, addr):
        return self.mem[addr]

    def __setitem__(self, addr, val):
        self.membus.write_byte_for_cpu(addr, val, self.cpu)


class BusCode:
    """Fetches of the CPU on such a bus. Each one can be refused, and the stop then names PC, so every byte
    moves PC and becomes `nextbyte`, as if the handler went through the instruction byte by byte."""

    def __init__(self, membus, cpu):
        self.membus = membus
        self.cpu = cpu

    def __getitem__(self, addr):
        cpu = self.cpu
        cpu.cells[REG_PC] = addr
        cpu.nextbyte = byte = self.membus.read_byte(addr)
        return byte


class Bc818x:
    A = bc818x_isa.REG_A
    CI = bc818x_isa.REG_CI
    DI = bc818x_isa.REG_DI
    CS = bc818x_isa.REG_CS
    DS = bc818x_isa.REG_DS
    F = bc818x_isa.REG_F
    SI = bc818x_isa.REG_SI
    SS = bc818x_isa.REG_SS
    PC = bc818x_isa.REG_PC
    EI = bc818x_isa.REG_EI
    XI = bc818x_isa.REG_XI
    ES = bc818x_isa.REG_ES
    XS = bc818x_isa.REG_XS

    CLC_ADD = bc818x_isa.ALU_ADD
    CLC_SUB = bc818x_isa.ALU_SUB
    CLC_AND = bc818x_isa.ALU_AND
    CLC_OR = bc818x_isa.ALU_OR
    CLC_XOR = bc818x_isa.ALU_XOR
    CLC_SHL = bc818x_isa.ALU_SHL
    CLC_SHR = bc818x_isa.ALU_SHR
    CLC_NOT = bc818x_isa.ALU_NOT
    CLC_OP_RNO = bc818x_isa.CLC_REGISTER_FORM
    CLC_INC = bc818x_isa.ALU_INC
    CLC_DEC = bc818x_isa.ALU_DEC

    CLC_EXT = bc818x_isa.CLC_EXT
    CLC_EXT_AR = bc818x_isa.ALU16_GROUP_ARITH
    CLC_EXT_BIN = bc818x_isa.ALU16_GROUP_BINARY

    CLC_MUL = bc818x_isa.ALU16_MUL
    CLC_DIV = bc818x_isa.ALU16_DIV
    CLC_MOD = bc818x_isa.ALU16_MOD
    CLC_ADD16 = bc818x_isa.ALU16_CODES['add']
    CLC_SUB16 = bc818x_isa.ALU16_CODES['sub']
    CLC_MUL16 = bc818x_isa.ALU16_CODES['mul']
    CLC_DIV16 = bc818x_isa.ALU16_CODES['div']
    CLC_MOD16 = bc818x_isa.ALU16_CODES['mod']
    CLC_INC16 = bc818x_isa.ALU16_CODES['inc']
    CLC_DEC16 = bc818x_isa.ALU16_CODES['dec']

    CLC_AND16 = bc818x_isa.ALU16_CODES['and']
    CLC_OR16 = bc818x_isa.ALU16_CODES['or']
    CLC_XOR16 = bc818x_isa.ALU16_CODES['xor']
    CLC_SHL16 = bc818x_isa.ALU16_CODES['shl']
    CLC_SHR16 = bc818x_isa.ALU16_CODES['shr']
    CLC_NOT16 = bc818x_isa.ALU16_CODES['not']

    STACKFRAME_TYPE_PUSH = bc818x_isa.STACKFRAME_PUSH
    STACKFRAME_TYPE_CALL = bc818x_isa.STACKFRAME_CALL

    def __init__(self, membus, iobus, debug, stack_top=None, cpu=bc818x_isa.CPU_BC8183,
                 forms=bc818x_isa.FORMS):
        self.membus = membus
        self.iobus = iobus
        self.cpu_name = cpu
        self.forms = tuple(forms)
        self.lacking_forms = bc818x_isa.forms_unavailable_on(cpu, self.forms)
        self.create_registers(membus.size - 1 if stack_top is None else stack_top)
        self.create_register_tables()
        self.bind_memory()
        self.create_arithmetic_and_logical_unit()
        self.create_instructions()
        self.install_feature_guard()
        self.kill = False
        self.executed = 0      # steps of the last `run_slice`
        self.debug = debug
        self.mesglog = []

    def bind_memory(self):
        """How the handlers reach memory (#303): `code[addr]` fetches, `mem[addr]` loads and stores.

        On the 64 KB `MemBus` both are its bytearray itself, and on a `BankedMemBus` (#305) its window: every
        address a handler forms is inside it, so no access can be refused, only the value of a store (`store`).
        When ROM write protection is enabled on that bus, loads and fetches still read the bytearray directly while stores go through `write_byte`.
        The bytearray and the list `cells` are bound into the handlers when the CPU is made, so neither may be
        replaced later. Any other bus is reached through `read_byte` and `write_byte` by an adapter, with the
        refusals where they always were."""
        membus = self.membus
        self.fetch_can_fault = not (type(membus) in (bc64_mem.MemBus, bc64_mem.BankedMemBus)
                                    and membus.size == 0x10000)
        if self.fetch_can_fault:
            self.mem = BusData(membus, self)
            self.code = BusCode(membus, self)
        elif membus.rom_protect is not None:
            self.mem = BusWriteData(membus, self)
            self.code = membus.mem
        else:
            self.mem = self.code = membus.mem

    def fetch_at(self, pc):
        """Move PC to `pc` (modulo 64 K), prefetch the byte there and return it: the general form of a fetch.

        The handlers of the common instructions have this inline, with one move of PC."""
        self.cells[REG_PC] = pc = pc & 0xffff
        self.nextbyte = byte = self.code[pc]
        return byte

    def inc_pc(self, val):
        """Move PC by `val` and fetch. For tests, tools and the keyboard rewind; no handler calls it."""
        self.fetch_at(self.cells[REG_PC] + val)

    # The instructions. `make_<NAME>(low)` returns the handler of the first byte with the opcode NAME and the
    # low nibble `low`; `create_instructions` calls it for all 256 bytes. What `low` says (a register, a
    # condition, a mode) is worked out there, once, and the handler does only what depends on the rest.
    # An invalid first byte gets a handler too: it ends in the KeyError of `masks` or in `get_addr_miss` when
    # it runs, not when it is made.
    # `op_<NAME>` runs the handler of the byte at PC as an instruction of that opcode. It takes it from
    # `base_handlers`, never from the active table, where a feature guard may wrap `op_<NAME>` itself.
    #
    # The fetch is inline (#303). A handler starts with PC on its first byte, reads its operand bytes from
    # `code` at PC + n, moves PC once and leaves the byte there in `nextbyte`. What a guest can see of the order:
    # - `mov #pair, r` prefetches before its store, so a store onto the next instruction comes too late for
    #   it. Every other instruction that writes memory (also `out`, by floppy DMA) prefetches after.
    # - PC as an operand, a missing register or pair and a device all see PC on the second byte (`mov r, #pair`
    #   and `mov #pair, r`: after the instruction). `other_register` and `missing_pair` put PC there first,
    #   so the common path does not have to.
    # - On a bus that can refuse a fetch, `code` moves PC with every byte it reads (`BusCode`).
    # The tables `high_cell` and `high_pair`, indexed by the whole operand byte, tell what its high nibble names.

    def other_register(self, regno, at, byte):
        """The value of the operand register `regno` when it is not an 8-bit one: PC, or a KeyError.

        `at` is the address of the operand byte `byte`, where PC and `nextbyte` are at that moment."""
        self.cells[REG_PC] = at & 0xffff
        self.nextbyte = byte
        return self.cells[regno] & self.masks[regno]

    def missing_pair(self, regno, at, byte):
        """`get_addr_miss` for a pair number in the operand byte `byte` at `at`, with PC there."""
        self.cells[REG_PC] = at & 0xffff
        self.nextbyte = byte
        return self.get_addr_miss(regno)

    def store(self, addr, val):
        """Store a value that may be wider than a byte (PC): the bus refuses and reports that one."""
        if val > 0xff:
            self.membus.write_byte(addr, val)
        else:
            self.mem[addr] = val

    def run_base(self, opcode):
        self.base_handlers[opcode << 4 | lo(self.nextbyte)]()

    def condition(self, code):
        """(flag, wanted) of a condition code: it is true when `cells[FLAG_BITS] & flag == wanted`."""
        flag = 1 << (code & bc818x_isa.COND_FLAG_MASK)
        return flag, 0 if code & bc818x_isa.COND_NEGATE else flag

    def op_NOP(self):
        self.fetch_at(self.cells[REG_PC] + 1)

    def make_NOP(self, low):
        return self.op_NOP

    def op_KIL(self):
        self.kill = True

    def make_KIL(self, low):
        return self.op_KIL

    def op_MOV_imm(self):
        self.run_base(bc818x_isa.OP_MOV_IMM)

    def make_MOV_imm(self, low):
        cells, code, masks = self.cells, self.code, self.masks
        if low not in self.byte_registers:
            def mov_other_imm():
                val = self.fetch_at(cells[REG_PC] + 1)
                cells[low] = val & masks[low]
                self.fetch_at(cells[REG_PC] + 1)        # `mov pc, 0x10` goes on at 0x11
            return mov_other_imm
        into_a = low == REG_A

        def mov_imm():
            pc = cells[REG_PC]
            cells[low] = val = code[(pc + 1) & 0xffff]
            if into_a:
                cells[FLAG_BITS] = cells[REG_F] = cells[FLAG_BITS] & KEPT_BY_ZN | ZN_FLAGS[val]
            cells[REG_PC] = pc = (pc + 2) & 0xffff
            self.nextbyte = code[pc]
        return mov_imm

    def op_MOV_reg(self):
        self.run_base(bc818x_isa.OP_MOV_REG)

    def make_MOV_reg(self, low):
        cells, code, masks, high_cell = self.cells, self.code, self.masks, self.high_cell
        if low not in self.byte_registers:
            def mov_other_reg():
                source = self.fetch_at(cells[REG_PC] + 1) >> 4
                mask = masks[low]           # the target is looked up first: it is the one a stop names
                cells[low] = cells[source] & masks[source] & mask
                self.fetch_at(cells[REG_PC] + 1)
            return mov_other_reg
        into_a = low == REG_A

        def mov_reg():
            pc = cells[REG_PC]
            byte = code[(pc + 1) & 0xffff]
            try:
                val = cells[high_cell[byte]]
            except IndexError:
                val = self.other_register(byte >> 4, pc + 1, byte) & 0xff
            cells[low] = val
            if into_a:
                cells[FLAG_BITS] = cells[REG_F] = cells[FLAG_BITS] & KEPT_BY_ZN | ZN_FLAGS[val]
            cells[REG_PC] = pc = (pc + 2) & 0xffff
            self.nextbyte = code[pc]
        return mov_reg

    def op_MOV_reg_mem(self):
        self.run_base(bc818x_isa.OP_MOV_REG_MEM)

    def make_MOV_reg_mem(self, low):
        cells, code, mem, masks, high_pair = self.cells, self.code, self.mem, self.masks, self.high_pair
        into_a = low == REG_A
        missing = low not in masks

        def mov_reg_mem():
            pc = cells[REG_PC]
            byte = code[(pc + 1) & 0xffff]
            cells[REG_PC] = pc = (pc + 2) & 0xffff
            self.nextbyte = code[pc]
            pair = high_pair[byte]
            if pair is None:
                self.get_addr_miss(byte >> 4)       # raises for a pair of a later CPU
                self.no_address_stop()
                return
            high, index = pair
            val = mem[cells[high] << 8 | cells[index]]
            if into_a:
                cells[REG_A] = val
                cells[FLAG_BITS] = cells[REG_F] = cells[FLAG_BITS] & KEPT_BY_ZN | ZN_FLAGS[val]
            elif missing:
                raise KeyError(low)
            else:
                cells[low] = val                    # a load into PC jumps, but the byte prefetched above runs first
        return mov_reg_mem

    def op_MOV_mem_reg(self):
        self.run_base(bc818x_isa.OP_MOV_MEM_REG)

    def make_MOV_mem_reg(self, low):
        cells, code, mem, masks, high_cell = self.cells, self.code, self.mem, self.masks, self.high_cell
        if low not in self.address_pairs:
            def mov_no_pair():
                self.fetch_at(cells[REG_PC] + 1)
                self.fetch_at(cells[REG_PC] + 1)
                self.get_addr_miss(low)     # raises for a pair of a later CPU
                self.no_address_stop()
            return mov_no_pair
        high, index = self.address_pairs[low]

        def mov_mem_reg():
            pc = cells[REG_PC]
            byte = code[(pc + 1) & 0xffff]
            cells[REG_PC] = pc = (pc + 2) & 0xffff
            self.nextbyte = code[pc]        # before the write: a store onto the next byte comes too late for it
            try:
                val = cells[high_cell[byte]]
            except IndexError:
                source = byte >> 4
                self.store(cells[high] << 8 | cells[index], cells[source] & masks[source])
                return
            mem[cells[high] << 8 | cells[index]] = val
        return mov_mem_reg

    def no_address_stop(self):
        """A `mov` through a number that names no pair halts like KIL, with PC after the instruction."""
        self.print_debug(f"====================== MEM ACCESS TROUBLE at {self.cells[REG_PC]:04x}")
        self.op_KIL()

    def op_CLC(self):
        self.run_base(bc818x_isa.OP_CLC)

    def make_CLC(self, low):
        cells, code, alu, high_cell = self.cells, self.code, self.alu, self.high_cell
        if low == Bc818x.CLC_EXT:
            return self.clc16_handler()
        if low in (Bc818x.CLC_INC, Bc818x.CLC_DEC, Bc818x.CLC_NOT):
            unary = alu[low]

            def clc_unary():
                cells[REG_PC] = pc = (cells[REG_PC] + 1) & 0xffff
                self.nextbyte = code[pc]
                unary(cells[REG_A], None)
            return clc_unary
        if low & Bc818x.CLC_OP_RNO:
            # The long register form 58 ro covers every op, including shl/shr: the op is in the second byte.
            # The short register form 5(o|8) r0 is a CPU-only alias that exists only for sub/and/or/xor
            # (o=1..4), because o|8 for shl/shr/not would be 0xD/0xE/0xF = inc/dec/EXT.
            alias = None if low == Bc818x.CLC_OP_RNO else alu[low & (Bc818x.CLC_OP_RNO - 1)]

            def clc_register():
                pc = cells[REG_PC]
                byte = code[(pc + 1) & 0xffff]
                try:
                    arg2 = cells[high_cell[byte]]
                except IndexError:
                    arg2 = self.other_register(byte >> 4, pc + 1, byte)
                cells[REG_PC] = pc = (pc + 2) & 0xffff
                self.nextbyte = code[pc]
                (alias or alu[byte & 0xf])(cells[REG_A], arg2)
            return clc_register
        oper = alu[low]

        def clc_imm():
            pc = cells[REG_PC]
            arg2 = code[(pc + 1) & 0xffff]
            cells[REG_PC] = pc = (pc + 2) & 0xffff
            self.nextbyte = code[pc]
            oper(cells[REG_A], arg2)
        return clc_imm

    def alu16_form(self, byte):
        """(operation or None, takes an immediate, is the register form) of the second byte of 5F."""
        group, op = byte >> 4, byte & 0xf
        # As the CPU has always decoded them, a one-pair code is one that has all the bits of inc, dec or not.
        if group == Bc818x.CLC_EXT_AR and any(byte & c == c for c in (Bc818x.CLC_INC16, Bc818x.CLC_DEC16)) \
                or group == Bc818x.CLC_EXT_BIN and byte & Bc818x.CLC_NOT16 == Bc818x.CLC_NOT16:
            return self.alu16.get(byte), False, False
        if op & Bc818x.CLC_OP_RNO:
            return self.alu16.get(byte & ~Bc818x.CLC_OP_RNO), False, True
        return self.alu16.get(byte), True, False

    def clc16_handler(self):
        """5F: the 16-bit ALU. The operation, its form and the pair are in the bytes after the first."""
        cells, code = self.cells, self.code
        forms = [self.alu16_form(byte) for byte in range(0x100)]
        # The register form's second pair follows from the first one. A first pair with no such rule has none.
        implied = {number: self.address_pairs[second] for number, second in bc818x_isa.ALU16_IMPLIED_PAIR.items()}

        def clc16():
            pc = cells[REG_PC]
            oper16, immediate, register_form = forms[code[(pc + 1) & 0xffff]]
            regno = code[(pc + 2) & 0xffff] >> 4
            arg2 = None
            if immediate:
                arg2 = code[(pc + 3) & 0xffff] << 8 | code[(pc + 4) & 0xffff]
                pc += 5
            else:
                pc += 3
            cells[REG_PC] = pc = pc & 0xffff
            self.nextbyte = code[pc]
            if oper16 is None:      # the length is known all the same: 5 bytes with the immediate word, else 3
                self.alu16_stop(5 if immediate else 3)
                return
            if register_form:
                if regno in implied:
                    high, index = implied[regno]
                    arg2 = cells[high] << 8 | cells[index]
                elif self.cpu_name == bc818x_isa.CPU_BC8186:
                    # The bc8183 still reports a foreign pair on the destination read (#215).
                    pair = next((name for name, numbers in bc818x_isa.BC8186_PAIRS.items() if regno in numbers),
                                f'pair number {regno:x}')
                    self.alu16_stop(3, f'no implied second pair for {pair}')
                    return
            oper16(regno, arg2)
        return clc16

    def alu16_stop(self, length, reason=None):
        """Stop on an unknown 16-bit ALU code (#299) or a missing implied pair (#315).

        Called with PC `length` bytes past the instruction (opcode, code, register byte and,
        in the immediate form, the 16-bit value). Like the unknown-EXT stop: one line on
        stderr and in the debug trace, PC back at the instruction, then `kill` (the machine
        halts as with KIL)."""
        start = (self.cells[REG_PC] - length) & 0xffff
        if reason is None:
            reason = 'unknown 16-bit ALU code {0:02x} {1:02x}'.format(
                self.mem[start], self.mem[(start + 1) & 0xffff])
        mesg = f'CLC at {start:04x}: {reason}, CPU stopped'
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.fetch_at(start)
        self.kill = True

    def get_addr(self, regno):
        pair = self.address_pairs.get(regno)
        if pair is None:
            return self.get_addr_miss(regno)
        cells = self.cells
        return (cells[pair[0]] << 8) | cells[pair[1]]

    def get_addr_miss(self, regno):
        """`get_addr` for a number that names no pair of this CPU (the miss path, #215).

        A pair of a later CPU raises ForeignRegisterError (the clean stop of `run_next_opcode`);
        any other number gives None."""
        foreign = self.foreign_pairs.get(regno)
        if foreign is not None:
            raise ForeignRegisterError('pair', *foreign)
        return None

    # A flag update makes the new flag bits in one step and stores them once, as the bits and as F.

    def store_flags(self, bits):
        cells = self.cells
        cells[FLAG_BITS] = cells[REG_F] = bits

    def set_flags(self, regno, val=None):
        # Z/N describe the stored (8-bit) value and change only for A; C/O use the raw val (#54) and
        # change only when one is given. With neither, the flag bits and F are left alone.
        cells = self.cells
        if regno == Bc818x.A:
            stored = cells[REG_A] if val is None else val & 0xff
            bits = cells[FLAG_BITS] & KEPT_BY_ZN | ZN_FLAGS[stored]
        elif val is not None:
            bits = cells[FLAG_BITS]
        else:
            return
        if val is not None:
            bits &= ~(CARRY_FLAG | OVERFLOW_FLAG)
            if val > 0xff:
                bits |= CARRY_FLAG
            if val > 0xff or val < 0:
                bits |= OVERFLOW_FLAG
        self.store_flags(bits)

    def op_JMP(self):
        self.run_base(bc818x_isa.OP_JMP)

    def make_JMP(self, low):
        cells, code, address_pairs = self.cells, self.code, self.address_pairs
        flag, wanted = self.condition(low)
        if low & bc818x_isa.JMP_SHORT:
            def jmp_short():
                pc = cells[REG_PC]
                byte = code[(pc + 1) & 0xffff]
                if cells[FLAG_BITS] & flag == wanted:
                    pc = cells[REG_CS] << 8 | byte
                else:
                    pc = (pc + 2) & 0xffff
                cells[REG_PC] = pc
                self.nextbyte = code[pc]
            return jmp_short

        def jmp_pair():
            pc = cells[REG_PC]
            byte = code[(pc + 1) & 0xffff]
            # The pair is looked up for a jump not taken too: `foreign_register_stop` finishes that one.
            pair = address_pairs.get(byte & 0xf)
            if pair is None:
                addr = self.missing_pair(byte & 0xf, pc + 1, byte)
            else:
                addr = cells[pair[0]] << 8 | cells[pair[1]]
            if cells[FLAG_BITS] & flag == wanted:
                pc = addr & 0xffff
            else:
                pc = (pc + 2) & 0xffff
            cells[REG_PC] = pc
            self.nextbyte = code[pc]
        return jmp_pair

    def op_JMR(self):
        self.run_base(bc818x_isa.OP_JMR)

    def make_JMR(self, low):
        cells, code, high_cell = self.cells, self.code, self.high_cell
        flag, wanted = self.condition(low)
        # The distance is a sign-magnitude byte and counts from the instruction itself.
        if low & bc818x_isa.JMR_REGISTER:
            def jmr_register():
                pc = cells[REG_PC]
                byte = code[(pc + 1) & 0xffff]
                try:
                    distance = cells[high_cell[byte]]
                except IndexError:
                    distance = self.other_register(byte >> 4, pc + 1, byte)
                if cells[FLAG_BITS] & flag == wanted:
                    if distance & 0x80:
                        distance = -(distance & 0x7f)
                    pc = (pc + distance) & 0xffff
                else:
                    pc = (pc + 2) & 0xffff
                cells[REG_PC] = pc
                self.nextbyte = code[pc]
            return jmr_register

        def jmr_imm():
            pc = cells[REG_PC]
            distance = code[(pc + 1) & 0xffff]
            if cells[FLAG_BITS] & flag == wanted:
                if distance & 0x80:
                    distance = -(distance & 0x7f)
                pc = (pc + distance) & 0xffff
            else:
                pc = (pc + 2) & 0xffff
            cells[REG_PC] = pc
            self.nextbyte = code[pc]
        return jmr_imm

    def stack_fault(self, name, addrs):
        """Stack bounds rule: every stack byte must lie inside memory (0 <= addr < size).

        The stack instructions check it inline and call this to report a broken bound: stop like
        KIL (PC, registers, SS:SI and memory untouched) with a line on stderr and in the debug trace.
        Returns True when the instruction must not run.
        """
        size = self.membus.size
        if all(0 <= a < size for a in addrs):
            return False
        if any(a >= size for a in addrs):
            reason = 'empty stack (read past the top of memory)'
        else:
            reason = 'stack overflow (write below 0x0000)'
        mesg = '{0} at {1:04x}: {2}, CPU stopped'.format(name, self.cells[REG_PC], reason)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True
        return True

    def _PSH(self, val):
        """Push a value that may be PC; `psh` of an 8-bit register has the same writes inline."""
        cells = self.cells
        addr = cells[REG_SS] << 8 | cells[REG_SI]
        self.mem[addr - 1] = Bc818x.STACKFRAME_TYPE_PUSH
        self.store(addr, val)
        addr -= 2
        cells[REG_SI] = addr & 0xff
        cells[REG_SS] = (addr >> 8) & 0xff

    def op_PSH(self):
        self.run_base(bc818x_isa.OP_PSH)

    def make_PSH(self, low):
        cells, code, mem, masks, size = self.cells, self.code, self.mem, self.masks, self.membus.size
        tag = Bc818x.STACKFRAME_TYPE_PUSH
        if low not in self.byte_registers:
            def psh_other():
                addr = cells[REG_SS] << 8 | cells[REG_SI]
                if not 1 <= addr < size:
                    self.stack_fault('PSH', [addr - 1, addr])
                    return
                self._PSH(cells[low] & masks[low])
                self.fetch_at(cells[REG_PC] + 1)
            return psh_other

        def psh():
            addr = cells[REG_SS] << 8 | cells[REG_SI]
            if not 1 <= addr < size:
                self.stack_fault('PSH', [addr - 1, addr])
                return
            val = cells[low]                # before SS:SI moves: it may be one of them
            mem[addr - 1] = tag
            mem[addr] = val
            addr -= 2
            cells[REG_SI] = addr & 0xff
            cells[REG_SS] = (addr >> 8) & 0xff
            cells[REG_PC] = pc = (cells[REG_PC] + 1) & 0xffff
            self.nextbyte = code[pc]
        return psh

    def op_POP(self):
        self.run_base(bc818x_isa.OP_POP)

    def make_POP(self, low):
        cells, code, mem, size = self.cells, self.code, self.mem, self.membus.size
        missing = low not in self.masks

        def pop():
            addr = (cells[REG_SS] << 8 | cells[REG_SI]) + 2
            if addr >= size:
                self.stack_fault('POP', [addr])
                return
            val = mem[addr]
            cells[REG_SI] = addr & 0xff
            cells[REG_SS] = (addr >> 8) & 0xff
            if missing:
                raise KeyError(low)
            cells[low] = val                # after SS:SI has moved: it may be one of them, or PC
            cells[REG_PC] = pc = (cells[REG_PC] + 1) & 0xffff
            self.nextbyte = code[pc]
        return pop

    def dumpmem(self, addr, expected, offset = 64):
        if(addr == expected):
            i = -offset
            while(i<128):
                a = self.membus.read_byte(addr + i + 0)
                b = self.membus.read_byte(addr + i + 1)
                c = self.membus.read_byte(addr + i + 2)
                d = self.membus.read_byte(addr + i + 3)
                aa = chr(a)
                bb = chr(b)
                cc = chr(c)
                dd = chr(d)
                print('{8:04x}: {0:02x} {1:02x} {2:02x} {3:02x} {4}{5}{6}{7}'.format(a, b, c, d, aa, bb, cc, dd, addr + i))
                i += 4

    def op_CAL(self):
        self.run_base(bc818x_isa.OP_CAL)

    def make_CAL(self, low):
        """cal, and clr (relative: the address is a 15-bit sign-magnitude distance)."""
        cells, code, mem, high_pair, size = self.cells, self.code, self.mem, self.high_pair, self.membus.size
        tag = Bc818x.STACKFRAME_TYPE_CALL
        direct = low & bc818x_isa.CAL_DIRECT
        relative = low & bc818x_isa.CAL_RELATIVE
        fetch_can_fault = self.fetch_can_fault

        def cal():
            stacktop = cells[REG_SS] << 8 | cells[REG_SI]
            if not 2 <= stacktop < size:
                self.stack_fault('CAL', [stacktop - 2, stacktop - 1, stacktop])
                return
            pc = cells[REG_PC]
            byte = code[(pc + 1) & 0xffff]
            if direct:
                addr = byte << 8 | code[(pc + 2) & 0xffff]
                back = (pc + 3) & 0xffff
            else:
                back = (pc + 2) & 0xffff
                pair = high_pair[byte]
                if pair is None:
                    # A number that names no pair fails at the end, with the frame written and PC after the `cal`.
                    addr = self.missing_pair(byte >> 4, pc + 1, byte)
                    if not fetch_can_fault:     # else the fetch of `back` below does it
                        self.fetch_at(back)
                else:
                    addr = cells[pair[0]] << 8 | cells[pair[1]]
            if fetch_can_fault:
                code[back]                  # the byte to return to is fetched before the frame is written

            mem[stacktop] = back & 0xff
            mem[stacktop - 1] = back >> 8
            mem[stacktop - 2] = tag
            stacktop -= 3
            cells[REG_SI] = stacktop & 0xff
            cells[REG_SS] = (stacktop >> 8) & 0xff

            if relative:
                if addr & 0x8000:
                    addr = -(addr & 0x7fff)
                addr += pc + 2
            cells[REG_PC] = pc = addr & 0xffff
            self.nextbyte = code[pc]
        return cal

    def op_RET(self):
        self.run_base(bc818x_isa.OP_RET)

    def make_RET(self, low):
        cells, code, mem, size = self.cells, self.code, self.mem, self.membus.size
        tag = Bc818x.STACKFRAME_TYPE_CALL

        def ret():
            addr = cells[REG_SS] << 8 | cells[REG_SI]
            if addr + 3 >= size:
                self.ret_short(addr)
                return
            frametype = mem[addr + 1]
            if frametype != tag:
                self.ret_other(addr, frametype)
                return
            pc = mem[addr + 2] << 8 | mem[addr + 3]
            addr += 3
            cells[REG_SI] = addr & 0xff
            cells[REG_SS] = (addr >> 8) & 0xff
            cells[REG_PC] = pc
            self.nextbyte = code[pc]
        return ret

    def ret_short(self, addr):
        """RET with fewer than three bytes above `addr` (SS:SI): no frame fits, so it always stops."""
        if self.stack_fault('RET', [addr + 1]):
            return
        if self.mem[addr + 1] == Bc818x.STACKFRAME_TYPE_CALL:
            needed = [addr + 2, addr + 3]
        else:
            needed = [addr + 2, addr + 3, addr + 4]
        self.stack_fault('RET', needed)

    def ret_other(self, addr, frametype):
        """RET with the tag `frametype`, not a call frame, above `addr` (SS:SI): through two push frames, or a stop."""
        mem = self.mem
        if addr + 4 >= self.membus.size:
            self.stack_fault('RET', [addr + 2, addr + 3, addr + 4])
            return
        if frametype != Bc818x.STACKFRAME_TYPE_PUSH:
            self.ret_stop('no call or push frame on top of the stack')
            return
        if mem[addr + 3] != Bc818x.STACKFRAME_TYPE_PUSH:
            self.ret_stop('single push frame on top of the stack')
            return
        pc = mem[addr + 2] << 8 | mem[addr + 4]     # two frames type push
        addr += 4
        self.cells[REG_SI] = addr & 0xff
        self.cells[REG_SS] = (addr >> 8) & 0xff
        self.fetch_at(pc)

    def ret_stop(self, reason):
        """RET found no frame to return through: stop like KIL (PC, registers, SS:SI, memory untouched)."""
        mesg = 'RET at {0:04x}: {1}, CPU stopped'.format(self.cells[REG_PC], reason)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True

    # IN and OUT are rare, so they take the general fetch. PC is on the second byte while the device
    # runs: the web machine moves it back by one to wait for a key (`bc64_web`).

    def op_IN(self):
        self.run_base(bc818x_isa.OP_IN)

    def make_IN(self, low):
        cells, masks = self.cells, self.masks
        port_in_register = low & bc818x_isa.IN_REGISTER

        def in_():
            byte = self.fetch_at(cells[REG_PC] + 1)
            regno = byte >> 4
            port = byte & 0xf
            if port_in_register:
                port = cells[port] & masks[port]
            mask = masks[regno]     # before the port read: a bc8183 stops on a bc8186 register (#215)
            cells[regno] = self.iobus.read_byte(port) & mask
            self.fetch_at(cells[REG_PC] + 1)
        return in_

    def op_OUT(self):
        self.run_base(bc818x_isa.OP_OUT)

    def make_OUT(self, low):
        cells, masks, set_flags = self.cells, self.masks, self.set_flags
        protected_bus = self.membus if (
            isinstance(self.membus, bc64_mem.MemBus) and self.membus.rom_protect is not None
        ) else None
        if low & bc818x_isa.OUT_REGISTER:
            if protected_bus is not None:
                def out_register():
                    byte = self.fetch_at(cells[REG_PC] + 1)
                    regno1 = byte >> 4
                    regno2 = byte & 0xf
                    port = cells[regno1] & masks[regno1]
                    val = cells[regno2] & masks[regno2]
                    set_flags(regno2, val)
                    with protected_bus.active_cpu(self):
                        self.iobus.write_byte(port, val)
                    self.fetch_at(cells[REG_PC] + 1)
                return out_register

            def out_register():
                byte = self.fetch_at(cells[REG_PC] + 1)
                regno1 = byte >> 4
                regno2 = byte & 0xf
                port = cells[regno1] & masks[regno1]
                val = cells[regno2] & masks[regno2]
                set_flags(regno2, val)
                self.iobus.write_byte(port, val)
                self.fetch_at(cells[REG_PC] + 1)
            return out_register
        regno = low & bc818x_isa.OUT_PORT_MASK

        if protected_bus is not None:
            def out_imm():
                val = self.fetch_at(cells[REG_PC] + 1)
                port = cells[regno] & masks[regno]
                with protected_bus.active_cpu(self):
                    self.iobus.write_byte(port, val)
                self.fetch_at(cells[REG_PC] + 1)
            return out_imm

        def out_imm():
            val = self.fetch_at(cells[REG_PC] + 1)
            port = cells[regno] & masks[regno]
            self.iobus.write_byte(port, val)
            self.fetch_at(cells[REG_PC] + 1)
        return out_imm

    def op_EXT(self):
        self.run_base(bc818x_isa.OP_EXT)

    def make_EXT(self, low):
        # The bc8186 frame and block instructions are in the tables of that CPU; a bc8183 has none.
        if low == bc818x_isa.EXT_JRX_ADDR:
            return self.jrx_addr_handler()
        if low == bc818x_isa.EXT_JRX_REG:
            return self.jrx_register_handler()
        if low in self.frame_ops:
            frame = self.frame_ops[low]
            if low == bc818x_isa.EXT_FRAME_MOV:
                return self.frame_mov_handler()
            return lambda: self.run_frame(frame, low)
        if low in self.block_ops:
            block = self.block_ops[low]
            return lambda: self.run_frame(block, low, 'block')
        return lambda: self.unknown_ext_stop(low)

    def unknown_ext_stop(self, subop):
        """A sub-opcode of EXT that this CPU does not have: stop like KIL, with PC on the instruction."""
        # A bc8186 sub-opcode on a CPU that lacks it gets the #299 message (D-4: no wrapper
        # on EXT, the check runs only on this miss path).
        if self.lacking_forms and self.feature_stop():
            return
        mesg = 'EXT at {0:04x}: unknown sub-opcode 0x{1:x}, CPU stopped'.format(self.cells[REG_PC], subop)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True

    def jrx_addr_handler(self):
        """E1 t0 hh ll: jrx t, :label, by a 15-bit sign-magnitude distance from the last byte."""
        cells, code, fetch_can_fault = self.cells, self.code, self.fetch_can_fault
        conditions = [self.condition(byte >> 4) for byte in range(0x100)]

        def jrx_addr():
            pc = cells[REG_PC]
            flag, wanted = conditions[code[(pc + 1) & 0xffff]]
            addr = code[(pc + 2) & 0xffff] << 8 | code[(pc + 3) & 0xffff]
            pc = (pc + 4) & 0xffff
            if cells[FLAG_BITS] & flag == wanted:
                if fetch_can_fault:
                    code[pc]                # the byte after the instruction is fetched for a jump taken too
                if addr & 0x8000:
                    addr = -(addr & 0x7fff)
                pc = (pc + addr - 1) & 0xffff
            cells[REG_PC] = pc
            self.nextbyte = code[pc]
        return jrx_addr

    def jrx_register_handler(self):
        """E2 (t+8)p: jrx t, pair."""
        cells, address_pairs = self.cells, self.address_pairs

        def jrx_register():
            at = cells[REG_PC] + 1
            byte = self.fetch_at(at)
            addr = self.get_addr(byte & 0xf)
            self.fetch_at(at + 1)
            if addr & 0x8000:       # before the condition: a number that names no pair fails here, taken or not
                addr = -(addr & 0x7fff)
            flag, wanted = self.condition(byte >> 4)
            if cells[FLAG_BITS] & flag == wanted:
                self.fetch_at(at + addr)
        return jrx_register

    def frame_mov_handler(self):
        """E3 rm oo: the frame mov with the short offset, the form a compiled function uses for its variables.

        The other offsets and the rejected operand bytes go to `frame_mov`."""
        cells, code, mem = self.cells, self.code, self.mem
        kind_mask, store_bit, word_bit = \
            bc818x_isa.FRAME_OFFSET_KIND_MASK, bc818x_isa.FRAME_STORE, bc818x_isa.FRAME_WORD
        moves = [None] * 0x100          # operand byte -> (store, register, low register of a pair or None)
        for byte in range(0x100):
            number = byte >> 4
            if byte & kind_mask != bc818x_isa.FRAME_OFFSET_SHORT:
                continue
            if byte & word_bit:
                if number in self.frame_pairs:
                    moves[byte] = (byte & store_bit, *self.frame_pairs[number])
            elif number in self.frame_registers:
                moves[byte] = (byte & store_bit, number, None)

        def frame_mov_short():
            pc = cells[REG_PC]
            byte = mem[(pc + 1) & 0xffff]
            move = moves[byte]
            if move is None:
                self.run_frame(partial(self.frame_mov, byte=byte), bc818x_isa.EXT_FRAME_MOV)
                return
            store, high, low = move
            offset = mem[(pc + 2) & 0xffff]
            if offset & 0x80:
                offset = -(offset & 0x7f)
            addr = ((cells[REG_XS] << 8 | cells[REG_XI]) + offset) & 0xffff
            if store:
                mem[addr] = cells[high]
                if low is not None:
                    mem[(addr + 1) & 0xffff] = cells[low]
            else:
                cells[high] = val = mem[addr]
                if low is not None:
                    cells[low] = mem[(addr + 1) & 0xffff]
                elif high == REG_A:     # Z/N only for a load into A, like mov a, #pair (D-5)
                    cells[FLAG_BITS] = cells[REG_F] = cells[FLAG_BITS] & KEPT_BY_ZN | ZN_FLAGS[val]
            cells[REG_PC] = pc = (pc + 3) & 0xffff
            self.nextbyte = code[pc]
        return frame_mov_short

    def run_frame(self, frame, subop, group='frame'):
        """Run the frame or block instruction at PC; a rejected operand stops the CPU cleanly (PC kept)."""
        start = self.cells[REG_PC]
        try:
            frame(start)
        except FrameOperandError as error:
            mesg = 'EXT at {0:04x}: {1} sub-opcode 0x{2:x} does not accept the operand byte {3:02x}, ' \
                   'CPU stopped'.format(start, group, subop, error.byte)
            print(mesg, file=sys.stderr)
            self.print_debug(mesg)
            self.kill = True

    def frame_address(self, kind, at):
        """The address xsxi + offset (mod 64 K) of a frame form whose offset of kind `kind` starts at
        `at`, and the address after the offset bytes."""
        mem = self.mem
        cells = self.cells
        if kind == bc818x_isa.FRAME_OFFSET_SHORT:
            byte = mem[at & 0xffff]
            offset = -(byte & 0x7f) if byte & 0x80 else byte
            after = at + 1
        elif kind == bc818x_isa.FRAME_OFFSET_LONG:
            word = (mem[at & 0xffff] << 8) | mem[(at + 1) & 0xffff]
            offset = -(word & 0x7fff) if word & 0x8000 else word
            after = at + 2
        else:
            byte = mem[at & 0xffff]
            if lo(byte):
                raise FrameOperandError(byte)
            if kind == bc818x_isa.FRAME_OFFSET_REG:
                if hi(byte) not in self.frame_registers:
                    raise FrameOperandError(byte)
                offset = cells[hi(byte)]
            else:
                pair = self.frame_pairs.get(hi(byte))
                if pair is None:
                    raise FrameOperandError(byte)
                offset = (cells[pair[0]] << 8) | cells[pair[1]]
            after = at + 1
        base = (cells[REG_XS] << 8) | cells[REG_XI]
        return (base + offset) & 0xffff, after

    def frame_mov(self, start, byte):
        """E3 rm [offset]: mov r|pp, #[xsxi+o] and mov #[xsxi+o], r|pp (big-endian words, G6).

        `byte` is the operand byte rm, which `frame_mov_short` has read: a bus sees one read of it."""
        number = hi(byte)
        mode = lo(byte)
        if mode & bc818x_isa.FRAME_WORD:
            pair = self.frame_pairs.get(number)
            if pair is None:
                raise FrameOperandError(byte)
        elif number not in self.frame_registers:
            raise FrameOperandError(byte)
        addr, after = self.frame_address(mode & bc818x_isa.FRAME_OFFSET_KIND_MASK, start + 2)
        mem = self.mem
        cells = self.cells
        if mode & bc818x_isa.FRAME_WORD:
            if mode & bc818x_isa.FRAME_STORE:
                mem[addr] = cells[pair[0]]
                mem[(addr + 1) & 0xffff] = cells[pair[1]]
            else:
                cells[pair[0]] = mem[addr]
                cells[pair[1]] = mem[(addr + 1) & 0xffff]
        elif mode & bc818x_isa.FRAME_STORE:
            mem[addr] = cells[number]
        else:
            cells[number] = mem[addr]
            self.set_flags(number)      # Z/N only for a load into A, like mov a, #pair (D-5)
        self.fetch_at(after)

    def frame_addr(self, start):
        """E4 pk [offset]: mov pp, [xsxi+o], the address itself (no memory access, no flags)."""
        byte = self.mem[(start + 1) & 0xffff]
        pair = self.frame_pairs.get(hi(byte))
        kind = lo(byte)
        if pair is None or kind > bc818x_isa.FRAME_OFFSET_KIND_MASK:
            raise FrameOperandError(byte)
        addr, after = self.frame_address(kind, start + 2)
        cells = self.cells
        cells[pair[0]] = addr >> 8
        cells[pair[1]] = addr & 0xff
        self.fetch_at(after)

    def frame_const(self, start):
        """E5 wk [offset] ii|hh ll: mov #[xsxi+o], 0xHH|0xHHHH (no flags)."""
        byte = self.mem[(start + 1) & 0xffff]
        width = hi(byte)
        kind = lo(byte)
        if width not in (0, bc818x_isa.FRAME_CONST_WORD) or kind > bc818x_isa.FRAME_OFFSET_KIND_MASK:
            raise FrameOperandError(byte)
        addr, after = self.frame_address(kind, start + 2)
        mem = self.mem
        if width == bc818x_isa.FRAME_CONST_WORD:
            # Both constant bytes are read before the first write, which may hit the operand itself.
            high = mem[after & 0xffff]
            low = mem[(after + 1) & 0xffff]
            mem[addr] = high
            mem[(addr + 1) & 0xffff] = low
            after += 2
        else:
            mem[addr] = mem[after & 0xffff]
            after += 1
        self.fetch_at(after)

    def frame_xsxi(self, start):
        """E6 dp: mov xsxi, pp (d = 0) and mov pp, xsxi (d = 1); no flags."""
        byte = self.mem[(start + 1) & 0xffff]
        pair = self.xsxi_pairs.get(lo(byte))
        direction = hi(byte)
        cells = self.cells
        if pair is None:
            raise FrameOperandError(byte)
        if direction == bc818x_isa.FRAME_XSXI_SET:
            cells[REG_XS], cells[REG_XI] = cells[pair[0]], cells[pair[1]]
        elif direction == bc818x_isa.FRAME_XSXI_GET:
            cells[pair[0]], cells[pair[1]] = cells[REG_XS], cells[REG_XI]
        else:
            raise FrameOperandError(byte)
        self.fetch_at(start + 2)

    def block_count(self, start):
        """The count (esei) of the block instruction at `start`, after the check of its operand byte."""
        byte = self.mem[(start + 1) & 0xffff]
        if byte != bc818x_isa.BLOCK_OPERAND:
            raise FrameOperandError(byte)
        return (self.cells[REG_ES] << 8) | self.cells[REG_EI]

    def block_end(self, start, count):
        """Store the new count. PC stays on the instruction, which is fetched again, until it is 0."""
        self.cells[REG_ES] = count >> 8
        self.cells[REG_EI] = count & 0xff
        self.fetch_at(start if count else start + 2)

    def step_pair(self, high, low):
        """Add 1 to the pair of the registers `high` and `low` (numbers), modulo 64 K; no flags."""
        cells = self.cells
        value = ((cells[high] << 8) | cells[low]) + 1
        cells[high] = (value >> 8) & 0xff
        cells[low] = value & 0xff

    # The block instructions (#302) move one byte per execution and change no flag. The pairs change
    # only after the byte is written, so after a refused access they describe the rest of the block.
    def block_cpl(self, start):
        """E8 60: cpl esei, one byte from csci to dsdi, both pairs go up."""
        count = self.block_count(start)
        if count:
            mem = self.mem
            cells = self.cells
            mem[(cells[REG_DS] << 8) | cells[REG_DI]] = mem[(cells[REG_CS] << 8) | cells[REG_CI]]
            self.step_pair(REG_CS, REG_CI)
            self.step_pair(REG_DS, REG_DI)
            count -= 1
        self.block_end(start, count)

    def block_cpr(self, start):
        """E9 60: cpr esei, the last byte of the block from csci+esei-1 to dsdi+esei-1; csci and dsdi stay."""
        count = self.block_count(start)
        if count:
            count -= 1
            mem = self.mem
            cells = self.cells
            source = (cells[REG_CS] << 8) | cells[REG_CI]
            target = (cells[REG_DS] << 8) | cells[REG_DI]
            mem[(target + count) & 0xffff] = mem[(source + count) & 0xffff]
        self.block_end(start, count)

    def block_fil(self, start):
        """EA 60: fil esei, one byte `a` to dsdi, dsdi goes up."""
        count = self.block_count(start)
        if count:
            cells = self.cells
            self.mem[(cells[REG_DS] << 8) | cells[REG_DI]] = cells[REG_A]
            self.step_pair(REG_DS, REG_DI)
            count -= 1
        self.block_end(start, count)

    def create_instructions(self):
        """The decode tables (#303), indexed by the full first byte.

        `base_handlers` holds what `make_<NAME>` returns and never changes. `handlers` is the active
        table, the one instructions are run from; an assignment to `instructions` changes it."""
        self.base_handlers = [None] * 0x100
        for nibble, name in bc818x_isa.OPCODE_NAMES.items():
            make = getattr(self, 'make_' + name)
            for low in range(0x10):
                self.base_handlers[nibble << 4 | low] = make(low)
        self.handlers = list(self.base_handlers)
        self.instructions = InstructionTable(
            {nibble: getattr(self, 'op_' + name) for nibble, name in bc818x_isa.OPCODE_NAMES.items()},
            self.handlers)

    def install_feature_guard(self):
        """Guard the forms of the table that this CPU lacks (#299).

        With no lacking form (every real table today) nothing is installed, so decode costs
        exactly what it did before (D-4). Otherwise only the opcodes whose first byte can start
        a lacking form are wrapped: before such an instruction runs, its bytes are matched
        against the table and a lacking form stops the CPU instead of running.

        A lacking form on an EXT sub-opcode that this CPU does not have (the bc8186 frame
        and block forms on a bc8183, #215, #302) needs no wrapper: it reaches the unknown-sub-opcode branch,
        which stops it with the same message. So the shipped table installs no wrapper and the
        bc8183's valid path costs nothing (D-4)."""
        self.guard_length = max((form.length for form in self.forms), default=0)
        guarded = [form for form in self.lacking_forms if not self.stops_in_ext(form)]
        if not guarded:
            return
        starts = set()
        for form in guarded:
            byte0 = [(index, mask, value) for index, mask, value in form.fixed if index < 2]
            for byte in range(0x100):
                if all(((byte & 0xf) if index else (byte >> 4)) & mask == value
                       for index, mask, value in byte0):
                    starts.add(byte)
        self.guard_starts = frozenset(starts)
        for nibble in {hi(byte) for byte in starts}:
            self.instructions[nibble] = self.guarded(self.instructions[nibble])

    @staticmethod
    def stops_in_ext(form):
        """True when `form` is an EXT form other than `jrx`: a CPU that lacks it stops in `unknown_ext_stop`."""
        if form.opcode != bc818x_isa.OP_EXT:
            return False
        for index, mask, value in form.fixed:
            if index == 1 and mask == 0xf:
                return value not in bc818x_isa.EXT_SUBOPS
        return False

    def guarded(self, instruction):
        def run_guarded():
            if self.nextbyte in self.guard_starts and self.feature_stop():
                return
            instruction()
        return run_guarded

    def feature_stop(self):
        """Stop when the instruction at PC is a form this CPU lacks. Returns True when stopped."""
        start = self.cells[REG_PC]
        data = bytearray()
        for offset in range(self.guard_length):
            addr = (start + offset) & 0xffff
            if addr >= self.membus.size:
                break
            data.append(self.mem[addr])
        form = bc818x_isa.form_for_bytes(bytes(data), self.forms)
        if form is None or form not in self.lacking_forms:
            return False
        mesg = '{0} at {1:04x} is a {2} instruction; {3} CPU stopped'.format(
            form.syntax, start, form.cpu, self.cpu_name)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True
        return True

    def create_registers(self, memsize):
        """The register state: `cells`, one list of ints indexed by register number (#303).

        `masks` maps the number of each register this CPU has to its widest value. The CPU code looks up
        the mask of every register number an instruction names, so a number without a register raises
        KeyError(number). `regs` and the attributes `pc`, `a`, ... are views of the same ints."""
        numbers = dict(bc818x_isa.registers_of(self.cpu_name))
        self.cells = [0] * (FLAG_BITS + 1)
        self.masks = {number: 0xffff if number == REG_PC else 0xff for number in numbers.values()}
        self.regs = {}
        for name, number in numbers.items():
            if number == REG_F:
                view = FlagsRegister(self.masks[number], self.cells, number, FLAG_BITS)
            else:
                view = Register(self.masks[number], 0, self.cells, number)
            self.regs[number] = view
            setattr(self, name, view)
        self.cells[REG_SS] = (memsize >> 8) & 0xff
        self.cells[REG_SI] = memsize & 0xff

    def create_register_tables(self):
        """The register pairs, and the tables of the miss paths (#215). A pair is a tuple (high, low) of
        register numbers.

        `address_pairs`: register number -> pair, for `get_addr`; either register selects the pair.
        `alu_pairs`: the pairs a 16-bit ALU result can be stored to. A bc8183 pair is there by its first
        register only (and `sssi` not at all), a bc8186 pair by either. `foreign_registers` and
        `foreign_pairs`: number -> (name, CPU[, index]) of a register or pair only a later CPU
        has; meeting one stops the CPU cleanly. A pair is listed by either of its numbers, as either
        selects it on the CPU that has it; `index` is True for the index register's number. `frame_ops`, `frame_registers`, `frame_pairs`, `xsxi_pairs`: the
        bc8186 frame instructions and the operands they accept; `block_ops`: its block instructions
        (all empty on a bc8183)."""
        own_registers = bc818x_isa.registers_of(self.cpu_name)
        own_pairs = bc818x_isa.pairs_of(self.cpu_name)
        self.foreign_registers = {}
        self.foreign_pairs = {}
        for cpu in bc818x_isa.CPU_NAMES:
            for name, number in bc818x_isa.CPU_REGISTERS[cpu].items():
                if name not in own_registers:
                    self.foreign_registers[number] = (name, cpu)
            for name, numbers in bc818x_isa.CPU_PAIRS[cpu].items():
                if name not in own_pairs:
                    # Either register's number selects the pair on the CPU that has it (`cal esei`
                    # may be A0 20 or A0 60), so both stop. A not-taken JMP with the index number
                    # still falls through (`foreign_register_stop`; test_cpu_control pins it).
                    self.foreign_pairs[numbers[0]] = (name, cpu)
                    self.foreign_pairs[numbers[1]] = (name, cpu, True)
        self.address_pairs = {}
        self.alu_pairs = {REG_CS: (REG_CS, REG_CI), REG_DS: (REG_DS, REG_DI), REG_A: (REG_A, REG_F)}
        for name, numbers in own_pairs.items():
            for number in numbers:
                self.address_pairs[number] = tuple(numbers)
                if name not in bc818x_isa.PAIRS:
                    self.alu_pairs[number] = tuple(numbers)
        self.frame_ops = {}
        self.frame_registers = frozenset()
        self.frame_pairs = {}
        self.xsxi_pairs = {}
        self.block_ops = {}
        if bc818x_isa.CPU_BC8186 in bc818x_isa.cpu_features(self.cpu_name):
            self.frame_ops = {
                bc818x_isa.EXT_FRAME_MOV: self.frame_mov,
                bc818x_isa.EXT_FRAME_ADDR: self.frame_addr,
                bc818x_isa.EXT_FRAME_CONST: self.frame_const,
                bc818x_isa.EXT_FRAME_XSXI: self.frame_xsxi,
            }
            self.block_ops = {
                bc818x_isa.EXT_BLOCK_CPL: self.block_cpl,
                bc818x_isa.EXT_BLOCK_CPR: self.block_cpr,
                bc818x_isa.EXT_BLOCK_FIL: self.block_fil,
            }
            self.frame_registers = frozenset(own_registers[name] for name in bc818x_isa.FRAME_REGISTER_NAMES)
            self.frame_pairs = self.pair_table(own_pairs, bc818x_isa.FRAME_PAIR_NAMES)
            self.xsxi_pairs = self.pair_table(own_pairs, bc818x_isa.FRAME_XSXI_PAIR_NAMES)

        self.create_operand_tables()

    def create_operand_tables(self):
        """What the high nibble of an operand byte names, indexed by the whole byte (#303).

        `high_cell`: the index in `cells` of an 8-bit register. For PC and for a number without a register it is
        an index past the end, so the one lookup that a valid operand needs also finds the others: they raise
        IndexError, and the handler asks `other_register`. `high_pair`: the pair of `address_pairs`, or None."""
        self.byte_registers = frozenset(self.masks) - {REG_PC}
        no_cell = len(self.cells)
        self.high_cell = [byte >> 4 if byte >> 4 in self.byte_registers else no_cell for byte in range(0x100)]
        self.high_pair = [self.address_pairs.get(byte >> 4) for byte in range(0x100)]

    def pair_table(self, pairs, names):
        """Pair number (its segment register) -> (high, low) register numbers, for the pairs `names`."""
        return {pairs[name][0]: tuple(pairs[name]) for name in names}

    # The operations of the 8-bit ALU. The result goes to A; Z and N describe the stored value (#54), C is the
    # unsigned carry or borrow and O the signed overflow. The operand can be wider than 8 bits when it is PC.

    def alu_add(self, arg1, arg2):
        val = arg1 + arg2
        cells = self.cells
        cells[REG_A] = stored = val & 0xff
        bits = cells[FLAG_BITS] & KEPT_BY_ZCNO | ZN_FLAGS[stored]
        if val > 0xff:
            bits |= CARRY_FLAG
        if (arg1 ^ val) & (arg2 ^ val) & 0x80:      # both operands have the sign the result has not
            bits |= OVERFLOW_FLAG
        cells[FLAG_BITS] = cells[REG_F] = bits

    def alu_sub(self, arg1, arg2):
        val = arg1 - arg2
        cells = self.cells
        cells[REG_A] = stored = val & 0xff
        bits = cells[FLAG_BITS] & KEPT_BY_ZCNO | ZN_FLAGS[stored]
        if val < 0:
            bits |= CARRY_FLAG
        if (arg1 ^ arg2) & (arg1 ^ val) & 0x80:     # the operands differ in sign, and the result from the first
            bits |= OVERFLOW_FLAG
        cells[FLAG_BITS] = cells[REG_F] = bits

    def store_alu(self, val, carry=0, overflow=0):
        """The result of the other operations: A, and the four flags (C and O set when not 0)."""
        cells = self.cells
        cells[REG_A] = stored = val & 0xff
        bits = cells[FLAG_BITS] & KEPT_BY_ZCNO | ZN_FLAGS[stored]
        if carry:
            bits |= CARRY_FLAG
        if overflow:
            bits |= OVERFLOW_FLAG
        cells[FLAG_BITS] = cells[REG_F] = bits

    def alu_and(self, arg1, arg2):
        self.store_alu(arg1 & arg2)

    def alu_or(self, arg1, arg2):
        self.store_alu(arg1 | arg2)

    def alu_xor(self, arg1, arg2):
        self.store_alu(arg1 ^ arg2)

    @staticmethod
    def shift_left_flags(val, count, width):
        # (C, O) of a left shift (#55, #161): C is the last bit shifted out
        # (bit width-count of val; 0 for a shift by 0 or by more than the
        # width). O is the signed overflow of E13 (as for `add x, x`): set
        # when the stored result read as signed differs from the signed
        # operand times 2**count. A count of width or more stores 0, which
        # equals the product only for a 0 operand (E12).
        if count == 0:
            return 0, 0
        if count >= width:
            return int(count == width and val & 1), int(val != 0)
        sign = 1 << (width - 1)
        mask = (1 << width) - 1
        signed = (val ^ sign) - sign
        res = (val << count) & mask
        res = (res ^ sign) - sign
        return (val >> (width - count)) & 1, int(res != signed << count)

    @staticmethod
    def shift_right_carry(val, count, width):
        # C of a right shift (#55): bit count-1 of val, 0 for a shift by 0
        # or by more than the width. (O is always 0.)
        if count == 0 or count > width:
            return 0
        return (val >> (count - 1)) & 1

    def alu_shl(self, arg1, arg2):
        carry, over = self.shift_left_flags(arg1, arg2, 8)
        val = (arg1 << min(arg2, 8)) & 0xff
        self.store_alu(val, carry, over)

    def alu_shr(self, arg1, arg2):
        carry = self.shift_right_carry(arg1, arg2, 8)
        val = arg1 >> min(arg2, 8)
        self.store_alu(val, carry)

    def alu_not(self, arg1, arg2):
        self.store_alu(~arg1)

    def alu_inc(self, arg1, arg2):
        self.alu_add(arg1, 1)

    def alu_dec(self, arg1, arg2):
        self.alu_sub(arg1, 1)

    def alu_setval16(self, reg, val, carry, overflow):
        high, low = self.alu_pairs[reg]
        cells = self.cells
        cells[high] = (val >> 8) & 0xff
        cells[low] = val & 0xff
        # Z/N from the stored value; C and O are set when `carry` and `overflow` are not 0.
        bits = cells[FLAG_BITS] & KEPT_BY_ZCNO
        if not val & 0xffff:
            bits |= ZERO_FLAG
        elif val & 0x8000:
            bits |= NEGATIVE_FLAG
        if carry:
            bits |= CARRY_FLAG
        if overflow:
            bits |= OVERFLOW_FLAG
        cells[FLAG_BITS] = cells[REG_F] = bits

    def alu_add16(self, reg, arg):
        a = self.get_addr(reg)
        val = a + arg
        self.alu_setval16(reg, val, val > 0xffff, (a ^ val) & (arg ^ val) & 0x8000)     # C and O as in alu_add

    def alu_sub16(self, reg, arg):
        a = self.get_addr(reg)
        val = a - arg
        self.alu_setval16(reg, val, val < 0, (a ^ arg) & (a ^ val) & 0x8000)            # C and O as in alu_sub

    def alu_mul16(self, reg, arg):
        val = self.get_addr(reg)
        val *= arg
        self.alu_setval16(reg, val, val > 0xffff, val > 0xffff)

    def alu_zero_divisor16(self):
        # div/mod by zero: destination and Z/N/C stay as they are, the
        # OVERFLOW flag is set for the program to test (jmp/jrx o).
        self.store_flags(self.cells[FLAG_BITS] | OVERFLOW_FLAG)

    def alu_div16(self, reg, arg):
        # The destination is read first, so a pair the CPU lacks stops it even for a zero divisor.
        val = self.get_addr(reg)
        if arg == 0:
            self.alu_zero_divisor16()
            return
        val //= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_mod16(self, reg, arg):
        val = self.get_addr(reg)
        if arg == 0:
            self.alu_zero_divisor16()
            return
        val %= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_inc16(self, reg, arg):
        self.alu_add16(reg, 1)

    def alu_dec16(self, reg, arg):
        self.alu_sub16(reg, 1)

    def alu_and16(self, reg, arg):
        val = self.get_addr(reg)
        val &= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_or16(self, reg, arg):
        val = self.get_addr(reg)
        val |= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_xor16(self, reg, arg):
        val = self.get_addr(reg)
        val ^= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_shl16(self, reg, arg):
        val = self.get_addr(reg)
        carry, over = self.shift_left_flags(val, arg, 16)
        self.alu_setval16(reg, (val << min(arg, 16)) & 0xffff, carry, over)

    def alu_shr16(self, reg, arg):
        val = self.get_addr(reg)
        carry = self.shift_right_carry(val, arg, 16)
        self.alu_setval16(reg, val >> min(arg, 16), carry, 0)
    
    def alu_not16(self, reg, arg):
        val = self.get_addr(reg)
        val = ~val
        self.alu_setval16(reg, val, 0, 0)

    def create_arithmetic_and_logical_unit(self):
        self.alu = {
            Bc818x.CLC_ADD: self.alu_add,
            Bc818x.CLC_SUB: self.alu_sub,
            Bc818x.CLC_AND: self.alu_and,
            Bc818x.CLC_OR: self.alu_or,
            Bc818x.CLC_XOR: self.alu_xor,
            Bc818x.CLC_SHL: self.alu_shl,
            Bc818x.CLC_SHR: self.alu_shr,
            Bc818x.CLC_NOT: self.alu_not,
            Bc818x.CLC_INC: self.alu_inc,
            Bc818x.CLC_DEC: self.alu_dec,
        }
        self.alu16 = {
            Bc818x.CLC_ADD16: self.alu_add16,
            Bc818x.CLC_SUB16: self.alu_sub16,
            Bc818x.CLC_MUL16: self.alu_mul16,
            Bc818x.CLC_DIV16: self.alu_div16,
            Bc818x.CLC_MOD16: self.alu_mod16,
            Bc818x.CLC_INC16: self.alu_inc16,
            Bc818x.CLC_DEC16: self.alu_dec16,

            Bc818x.CLC_AND16: self.alu_and16,
            Bc818x.CLC_OR16: self.alu_or16,
            Bc818x.CLC_XOR16: self.alu_xor16,
            Bc818x.CLC_SHL16: self.alu_shl16,
            Bc818x.CLC_SHR16: self.alu_shr16,
            Bc818x.CLC_NOT16: self.alu_not16
        }

    def set_reg(self, regno, val):
        reg = self.registers[regno]
        reg.set(val)

    def get_reg(self, regno):
        reg = self.registers[regno]
        return reg.get()
    
    def process_frame(self, cpustackstart, cpuframetype):
        lastcpustackstart = cpustackstart
        if cpuframetype == Bc818x.STACKFRAME_TYPE_CALL:
            if cpustackstart + 2 < self.membus.size:
                cpuframe = (self.membus.read_byte(cpustackstart + 1) << 8) | self.membus.read_byte(cpustackstart + 2)
                cpustackstart += 3
                cpuframetypestr = 'CAL'
                return cpustackstart, lastcpustackstart, cpuframe, cpuframetypestr    
        else:
            if cpustackstart + 1 < self.membus.size:
                cpuframe = self.membus.read_byte(cpustackstart + 1)
                cpustackstart += 2
                cpuframetypestr = 'VAL'
                return cpustackstart, lastcpustackstart, cpuframe, cpuframetypestr

        cpuframe = None
        cpuframetypestr = 'ERR'

        return cpustackstart, lastcpustackstart, cpuframe, cpuframetypestr
    
    def print_cpu_stack(self):
        print(":::CPU stack:::")
        self.print_debug(":::CPU stack:::")
        cpustackstart = self.get_addr(Bc818x.SS) + 1
        lastcpustackstart = cpustackstart
        if(cpustackstart >= self.membus.size):
            print(":::empty:::")
            self.print_debug(":::empty:::")
            return
        
        cpuframetype = self.membus.read_byte(cpustackstart)
        cpustackstart, lastcpustackstart, cpuframe, cpuframetypestr = self.process_frame(cpustackstart, cpuframetype)
        if cpuframe is None:
            print(":::empty:::")
            self.print_debug(":::empty:::")
            return
        
        while(cpuframetype > 0 and cpustackstart <= self.membus.size):
            msg = "{0} {1:04x}: {2:04x}".format(cpuframetypestr, lastcpustackstart, cpuframe)
            print(msg)
            self.print_debug(msg)

            cpustackstart, lastcpustackstart, cpuframe, cpuframetypestr = self.process_frame(cpustackstart, cpuframetype)
            
            if cpuframe is not None and cpustackstart < self.membus.size:
                cpuframetype = self.membus.read_byte(cpustackstart)
            else: cpuframetype = 0

        print(":::end of stack:::")
        self.print_debug(":::end of stack:::")

    def run_next_opcode(self):
        byte = self.nextbyte
        try:
            self.handlers[byte]()
        except Exception as error:
            if not self.miss_stop(byte, error):
                raise
        if self.debug:
            self.print_context()

    def miss_stop(self, byte, error):
        """The miss path of the instruction with the first byte `byte`: a valid one never gets here (D-10).

        True when it ended in a clean stop (or in the resumed JMP of `foreign_register_stop`). False after
        the report of any other exception, which the caller raises on."""
        if isinstance(error, bc64_mem.MemoryAccessError):
            self.memory_stop(error)
        elif not self.foreign_register_miss(hi(byte), error):
            mesg = 'exception at {0:04x}'.format(self.cells[REG_PC])
            print(mesg)
            self.print_debug(mesg)
            self.print_cpu_stack()
            return False
        return True

    def foreign_register_miss(self, nibble, error):
        """`foreign_register_stop`, with a bus refusal raised inside it ending in the memory stop."""
        try:
            return self.foreign_register_stop(nibble, error)
        except bc64_mem.MemoryAccessError as bus_error:
            self.memory_stop(bus_error)
            return True

    def memory_stop(self, error):
        """The bus refused an access (address outside memory or a non-byte value, #63): stop cleanly.

        One line on stderr and in the debug trace, then `kill` (the machine halts as with KIL). PC is
        left as at the fault and partial effects of the instruction are not undone."""
        mesg = 'MEM at {0:04x}: {1}, CPU stopped'.format(self.cells[REG_PC], error)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True

    def foreign_register_stop(self, nibble, error):
        """Stop cleanly when the instruction (opcode nibble `nibble`) names a register or pair that
        only a later CPU has (#215, D-10). Returns False for any other exception.

        A register is a miss of `self.masks` (KeyError raised in this module), a pair (by either of its
        numbers) a miss of `get_addr` (ForeignRegisterError). A JMP that is not taken and names a pair
        by its index register's number is no stop: a bc8183 program may hold 2 or 3 in the field of a
        jump it never takes (test_cpu_control), so the JMP falls through as before #215. PC goes back on the instruction: each handler meets the
        register at a fixed number of bytes past its start, before it changes any state, except POP,
        which has moved SS:SI by then: the stop puts it back. So the stop changes nothing but PC
        (back on the instruction) and `kill`."""
        pc = self.cells[REG_PC]
        if isinstance(error, ForeignRegisterError):
            if error.index and nibble == bc818x_isa.OP_JMP and not self.jmp_taken(pc - 1):
                self.fetch_at(pc + 1)   # PC is on the pair byte (6t pp): finish the not-taken jump
                return True
            kind, name, cpu = error.kind, error.name, error.cpu
        elif isinstance(error, KeyError) and len(error.args) == 1 \
                and error.args[0] in self.foreign_registers and self.raised_here(error):
            kind = 'register'
            name, cpu = self.foreign_registers[error.args[0]]
        else:
            return False
        if nibble == bc818x_isa.OP_PSH or nibble == bc818x_isa.OP_POP:
            back = 0
        elif nibble == bc818x_isa.OP_MOV_REG_MEM or nibble == bc818x_isa.OP_MOV_MEM_REG:
            back = 2
        elif nibble == bc818x_isa.OP_CLC and kind == 'pair':
            # 5F kk p0 (3 bytes) meets the pair at its end, 5F kk p0 hh ll (5) after the word.
            # In the 5-byte form the byte 3 back is the pair byte (high nibble 2, 3, 6 or 7), never 5F.
            back = 3 if self.mem[(pc - 3) & 0xffff] == bc818x_isa.OP_CLC << 4 | bc818x_isa.CLC_EXT \
                else 5
        else:
            back = 1
        start = (pc - back) & 0xffff
        if nibble == bc818x_isa.OP_POP:
            cells = self.cells
            addr = (cells[REG_SS] << 8 | cells[REG_SI]) - 2
            cells[REG_SI] = addr & 0xff
            cells[REG_SS] = (addr >> 8) & 0xff
        mesg = '{0} at {1:04x} names the {2} {3} {4}; {5} CPU stopped'.format(
            bc818x_isa.OPCODE_NAMES[nibble].split('_')[0], start, cpu, kind, name, self.cpu_name)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.fetch_at(start)
        self.kill = True
        return True

    def jmp_taken(self, at):
        """True when the JMP at `at` jumps on the current flags (the test of `make_JMP`)."""
        opcode = lo(self.mem[at & 0xffff])
        test = self.cells[FLAG_BITS] >> (opcode & bc818x_isa.COND_FLAG_MASK) & 1
        if opcode & bc818x_isa.COND_NEGATE == bc818x_isa.COND_NEGATE:
            test = not test
        return test

    @staticmethod
    def raised_here(error):
        """True when the innermost frame of `error` is code of this module."""
        tb = error.__traceback__
        while tb.tb_next is not None:
            tb = tb.tb_next
        return tb.tb_frame.f_code.co_filename == __file__

    def filelog(self, messages):
        with open('cpudebug.log', 'a') as fhandle:
            fhandle.writelines(messages)
            fhandle.close()

    def print_debug(self, mesg):
        if self.debug:
            self.mesglog.append(mesg+'\n')

    def flush_debug(self):
        if self.debug:
            self.filelog(self.mesglog)
            self.mesglog = []

    def print_context(self):
        self.print_debug('')
        self.print_debug("PC: 0x{0:04x} next: 0x{1:02x}".format(
            self.cells[REG_PC], self.nextbyte))
        self.print_debug("SS: 0x{0:02x} SI: 0x{1:02x}".format(
            self.cells[REG_SS], self.cells[REG_SI]))
        self.print_debug("A:  0x{0:02x} F:  0b{1:08b}".format(
            self.cells[REG_A], self.cells[REG_F]))
        self.print_debug("CS: 0x{0:02x} CI: 0x{1:02x}".format(
            self.cells[REG_CS], self.cells[REG_CI]))
        self.print_debug("DS: 0x{0:02x} DI: 0x{1:02x}".format(
            self.cells[REG_DS], self.cells[REG_DI]))
        self.flush_debug()

    # The run loops (#303). `run_slice` picks one at its start and each leaves in `executed` the number of
    # steps that returned, however it ends: an instruction whose exception leaves the step is not counted.

    def run(self):
        try:
            self.run_slice(None)
        finally:
            self.flush_debug()

    def run_slice(self, limit, stop_at=None):
        """One run or slice: the start context, instructions until KIL or `limit` of them (None: no limit),
        the KILL line.

        True on KIL, False on reaching `stop_at` after a step or exhausting the limit.
        The caller flushes the trace. The fast loop runs
        unless the trace is on or `run_next_opcode` is replaced, on the instance or on the class."""
        self.executed = 0
        if stop_at is not None:
            check_stop_address(stop_at)
        self.inc_pc(0)
        self.print_context()
        fast = not self.debug and self.run_next_opcode == ORIGINAL_STEP.__get__(self)
        if stop_at is None:
            loop = self.run_fast if fast else self.run_traced
        else:
            loop = partial(self.run_fast_to if fast else self.run_traced, stop_at=stop_at)
        if limit is None:
            self.run_to_halt(loop)
        else:
            loop(limit)
        if not self.kill:
            return False
        self.print_debug(f"====================== KILL at {self.cells[REG_PC]:04x}")
        return True

    def run_to_halt(self, loop):
        """`loop` in chunks until KIL or the stop address. Going on to the next chunk is no new start: no refetch, no context."""
        earlier = 0
        try:
            while not loop(UNLIMITED_CHUNK):
                earlier += self.executed
        finally:
            self.executed += earlier

    def run_fast(self, limit):
        """The handlers straight from the active table: no trace and no step method."""
        if self.kill:
            self.executed = 0
            return True
        handlers = self.handlers        # changed in place by an assignment to `instructions`
        done = 0
        try:
            for done in range(limit):
                byte = self.nextbyte
                try:
                    handlers[byte]()
                except Exception as error:
                    if not self.miss_stop(byte, error):
                        raise
                if self.kill:
                    done += 1
                    return True
            done = max(limit, 0)
            return False
        finally:
            self.executed = done

    def run_fast_to(self, limit, stop_at):
        """Like run_fast, but finish the chunk on a PC match as well as a halt."""
        handlers, cells = self.handlers, self.cells
        count = 0
        try:
            while not self.kill:
                if count >= limit:
                    return False
                byte = self.nextbyte
                try:
                    handlers[byte]()
                except Exception as error:
                    if not self.miss_stop(byte, error):
                        raise
                count += 1
                if cells[REG_PC] == stop_at:
                    return True
            return True
        finally:
            self.executed = count

    def run_traced(self, limit, stop_at=None):
        """`run_next_opcode` once per instruction, which writes the trace and keeps replacements working."""
        count = 0
        try:
            while not self.kill:
                if count >= limit:
                    return False
                self.run_next_opcode()
                count += 1
                if stop_at is not None and self.cells[REG_PC] == stop_at:
                    return True
            return True
        finally:
            self.executed = count

    def runAsync(self):
        self.inc_pc(0)
        self.print_context()
        while not self.kill and not self.env:
            self.run_next_opcode()


# The steps an unlimited run asks of a loop at a time: `range` and the step count stay in machine integers.
UNLIMITED_CHUNK = sys.maxsize

# `run_slice` runs the fast loop only when `run_next_opcode` is still this one.
ORIGINAL_STEP = Bc818x.run_next_opcode
