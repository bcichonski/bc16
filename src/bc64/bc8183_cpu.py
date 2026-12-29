import sys
import bc818x_isa
from bc64 import bc64_mem
# 8183 cpu version 1.6 (20261228): bc8186 block instructions cpl, cpr and fil (#302)
# 8183 cpu version 1.5 (20261222): a bus refusal (MemoryAccessError) stops the CPU cleanly (#63)
# 8183 cpu version 1.4 (20261221): bc8186 registers, pairs and frame instructions; a bc8183 stops cleanly on a
# bc8186 register or pair (#215)
# 8183 cpu version 1.3 (20261221): CPU feature sets and the form guard, clean stop on an unknown 5F code (#299)
def hi(b):
    return (b >> 4) & 0xf


def lo(b):
    return b & 0xf


class Register:
    def __init__(self, max_value, curr_value=0):
        self.val = curr_value if curr_value is not None else 0
        self.max_value = max_value

    def set(self, val):
        while(val < 0):
            val += self.max_value + 1
        self.val = val & self.max_value

    def get(self):
        return self.val

    def inc(self, val):
        self.set(self.val + val)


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


class FlagsRegister(Register):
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

    def __init__(self, max_value):
        self.zero = Register(0x1, 0x1)
        self.carry = Register(0x1)
        self.negative = Register(0x1)
        self.overflow = Register(0x1)
        self.b4 = Register(0x1)
        self.b5 = Register(0x1)
        self.b6 = Register(0x1)
        self.b7 = Register(0x1)
        self.flags = {
            FlagsRegister.ZERO: self.zero,
            FlagsRegister.CARRY: self.carry,
            FlagsRegister.NEGATIVE: self.negative,
            FlagsRegister.OVERFLOW: self.overflow,
            FlagsRegister.B4: self.b4,
            FlagsRegister.B5: self.b5,
            FlagsRegister.B6: self.b6,
            FlagsRegister.B7: self.b7
        }
        super().__init__(max_value, self._getflagsval())

    def _getflagsval(self):
        # Bit n of F is the flag whose key is n (ZERO..OVERFLOW are 0..3, B4..B7 are 4..7).
        return (self.zero.val | self.carry.val << 1 | self.negative.val << 2 | self.overflow.val << 3
                | self.b4.val << 4 | self.b5.val << 5 | self.b6.val << 6 | self.b7.val << 7)

    def set_flag(self, flag, val):
        # F is rebuilt from the flag bits, so a value written with set() keeps only until the next set_flag.
        reg = self.flags[flag]
        reg.val = int(val) & reg.max_value
        self.val = self._getflagsval() & self.max_value

    def get_flag(self, flag):
        return bool(self.flags[flag].get())


class Bc8183:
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
        self.create_instructions()
        self.install_feature_guard()
        self.create_arithmetic_and_logical_unit()
        self.kill = False
        self.debug = debug
        self.mesglog = []

    def inc_pc(self, val):
        self.pc.inc(val)
        self.nextbyte = self.membus.read_byte(self.pc.get())

    def op_NOP(self):
        self.inc_pc(1)

    def op_KIL(self):
        self.kill = True

    def op_MOV_imm(self):
        regno = lo(self.nextbyte)
        self.inc_pc(1)
        self.regs[regno].set(self.nextbyte)
        self.set_flags(regno)
        self.inc_pc(1)

    def op_MOV_reg(self):
        regno1 = lo(self.nextbyte)
        self.inc_pc(1)
        regno2 = hi(self.nextbyte)
        self.regs[regno1].set(self.regs[regno2].get())
        self.set_flags(regno1)
        self.inc_pc(1)

    def op_MOV_reg_mem(self):
        regno1 = lo(self.nextbyte)
        self.inc_pc(1)
        regno2 = hi(self.nextbyte)
        self.inc_pc(1)
        addr = self.get_addr(regno2)
        if addr is not None:
            val = self.membus.read_byte(addr)
            self.regs[regno1].set(val)
            self.set_flags(regno1)
        else:
            self.print_debug(f"====================== MEM ACCESS TROUBLE at {self.pc.get():04x}")
            self.op_KIL()

    def op_MOV_mem_reg(self):
        regno1 = lo(self.nextbyte)
        self.inc_pc(1)
        regno2 = hi(self.nextbyte)
        self.inc_pc(1)
        addr = self.get_addr(regno1)
        if addr is not None:
            val = self.regs[regno2].get()
            self.membus.write_byte(addr, val)
        else:
            self.print_debug(f"====================== MEM ACCESS TROUBLE at {self.pc.get():04x}")
            self.op_KIL()

    def op_CLC(self):
        subcode = lo(self.nextbyte)
        self.inc_pc(1)
        arg2 = None
        if subcode == Bc8183.CLC_OP_RNO:
            regno = hi(self.nextbyte)
            subcode = lo(self.nextbyte)
            arg2 = self.regs[regno].get()
            self.inc_pc(1)
        elif subcode == Bc8183.CLC_INC or \
                subcode == Bc8183.CLC_DEC or \
                subcode == Bc8183.CLC_NOT:
            pass
        elif subcode == Bc8183.CLC_EXT:
            subcode = hi(self.nextbyte)
            suboper = lo(self.nextbyte)
            self.inc_pc(1)
            regno = hi(self.nextbyte)
            self.inc_pc(1)
            arg2 = None
            regno2 = None
            opersubcode = (subcode << 4) | suboper

            singlearg = ((opersubcode & Bc8183.CLC_INC16) == Bc8183.CLC_INC16 and (subcode == Bc8183.CLC_EXT_AR)) \
              or ((opersubcode & Bc8183.CLC_DEC16) == Bc8183.CLC_DEC16 and (subcode == Bc8183.CLC_EXT_AR)) \
              or ((opersubcode & Bc8183.CLC_NOT16) == Bc8183.CLC_NOT16 and (subcode == Bc8183.CLC_EXT_BIN))

            register_form = not singlearg and suboper & bc818x_isa.ALU16_REGISTER_FORM
            if register_form:
                opersubcode &= ~bc818x_isa.ALU16_REGISTER_FORM
            elif not singlearg:
                b1 = self.nextbyte
                self.inc_pc(1)
                arg2 = (b1 << 8) | self.nextbyte
                self.inc_pc(1)

            try:
                oper16 = self.alu16[opersubcode]
            except KeyError:
                # Only a code the CPU lacks gets here; the valid path is the plain lookup (D-4).
                self.alu16_stop(3 if singlearg or register_form else 5)
                return
            if register_form:
                # Both CPUs ignore the low nibble. A bc8183 reports a foreign pair on the
                # destination read as before. A bc8186 owns esei/xsxi but has no partner for them.
                regno2 = bc818x_isa.ALU16_IMPLIED_PAIR.get(regno)
                if regno2 is not None:
                    arg2 = self.alu_getval16(regno2)
                elif self.cpu_name == bc818x_isa.CPU_BC8186:
                    pair = next((name for name, numbers in bc818x_isa.BC8186_PAIRS.items() if regno in numbers),
                                f'pair number {regno:x}')
                    self.alu16_stop(3, f'no implied second pair for {pair}')
                    return
            oper16(regno, arg2, regno2)
            return
        else:
            # The long register form 58 ro (the == CLC_OP_RNO branch above) covers every
            # op, including shl/shr. This branch is the short register form 5(o|8) r0,
            # a CPU-only alias that exists only for sub/and/or/xor (o=1..4), because
            # o|8 for shl/shr/not would be 0xD/0xE/0xF = inc/dec/EXT.
            if subcode & Bc8183.CLC_OP_RNO == \
                    Bc8183.CLC_OP_RNO:
                regno = hi(self.nextbyte)
                subcode = subcode & (Bc8183.CLC_OP_RNO - 1)
                arg2 = self.regs[regno].get()
            else:
                arg2 = self.nextbyte
            self.inc_pc(1)
        oper = self.alu[subcode]
        oper(self.a.get(), arg2)

    def alu16_stop(self, length, reason=None):
        """Stop cleanly on an unknown 16-bit ALU code (#299) or a missing implied pair (#315).

        Called with PC `length` bytes past the instruction (opcode, code, register byte and,
        in the immediate form, the 16-bit value). Like the unknown-EXT stop: one line on
        stderr and in the debug trace, PC back at the instruction, then `kill` (the machine
        halts as with KIL)."""
        start = (self.pc.get() - length) & 0xffff
        if reason is None:
            reason = 'unknown 16-bit ALU code {0:02x} {1:02x}'.format(
                self.membus.read_byte(start), self.membus.read_byte((start + 1) & 0xffff))
        mesg = f'CLC at {start:04x}: {reason}, CPU stopped'
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.pc.set(start)
        self.inc_pc(0)
        self.kill = True

    def get_addr(self, regno):
        if(regno == Bc8183.CI or regno == Bc8183.CS):
            hi = self.cs.get()
            lo = self.ci.get()
        elif (regno == Bc8183.DI or regno == Bc8183.DS):
            hi = self.ds.get()
            lo = self.di.get()
        elif (regno == Bc8183.SI or regno == Bc8183.SS):
            hi = self.ss.get()
            lo = self.si.get()
        elif (regno == Bc8183.A or regno == Bc8183.F):
            hi = self.a.get()
            lo = self.f.get()
        else:
            return self.get_addr_miss(regno)
        addr = (hi << 8) | lo
        return addr

    def get_addr_miss(self, regno):
        """`get_addr` for a number that is not a bc8183 pair (the miss path, #215).

        A pair of this CPU beyond the bc8183's (bc8186: `esei`, `xsxi`) gives its address; a pair
        of a later CPU raises ForeignRegisterError (the clean stop of `run_next_opcode`); any other
        number gives None, as before."""
        pair = self.extra_address_pairs.get(regno)
        if pair is not None:
            return (pair[0].get() << 8) | pair[1].get()
        foreign = self.foreign_pairs.get(regno)
        if foreign is not None:
            raise ForeignRegisterError('pair', *foreign)
        return None

    def set_flags(self, regno, val=None):
        # Z/N describe the stored (8-bit) value; C/O use the raw val (#54).
        if regno == Bc8183.A:
            if val is None:
                zn = self.a.get()
            else:
                zn = val & 0xff
            self.f.set_flag(FlagsRegister.ZERO, int(zn == 0))
            self.f.set_flag(FlagsRegister.NEGATIVE,
                            int(zn & 0x80 == 0x80))
        if val is not None:
            self.f.set_flag(FlagsRegister.CARRY, int(val > 0xff))
            self.f.set_flag(FlagsRegister.OVERFLOW, int(val > 0xff or val < 0))

    def set_flags16(self, val, carry=None, overflow=None):
        # carry/overflow None: legacy C/O of shl16/shr16, kept as is (#55).
        stored = val & 0xffff
        self.f.set_flag(FlagsRegister.ZERO, int(stored == 0))
        self.f.set_flag(FlagsRegister.NEGATIVE, int(stored & 0x8000 == 0x8000))
        if carry is None:
            carry = int(val > 0xffff)
            overflow = int(val > 0xffff or val < 0)
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, overflow)

    def set_flags_alu(self, val, carry, overflow):
        # 8-bit arithmetic/logic into A (#54): Z/N from the stored value,
        # C = unsigned carry/borrow, O = signed overflow, both given.
        stored = val & 0xff
        self.f.set_flag(FlagsRegister.ZERO, int(stored == 0))
        self.f.set_flag(FlagsRegister.NEGATIVE, int(stored & 0x80 == 0x80))
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, overflow)

    @staticmethod
    def add_flags(a, b, r, mask):
        # C, O of the sum r = a + b for operands within mask (0xff / 0xffff)
        sign = (mask + 1) >> 1
        carry = int(r > mask)
        overflow = int((a & sign) == (b & sign) and (r & sign) != (a & sign))
        return carry, overflow

    @staticmethod
    def sub_flags(a, b, r, mask):
        # C (borrow), O of the difference r = a - b
        sign = (mask + 1) >> 1
        carry = int(r < 0)
        overflow = int((a & sign) != (b & sign) and (r & sign) != (a & sign))
        return carry, overflow

    def op_JMP(self):
        opcode = lo(self.nextbyte)
        regno = opcode & bc818x_isa.COND_FLAG_MASK
        neg = opcode & bc818x_isa.COND_NEGATE == bc818x_isa.COND_NEGATE
        test = self.f.get_flag(regno)
        if neg:
            test = not test
        shortmode = opcode & bc818x_isa.JMP_SHORT == bc818x_isa.JMP_SHORT
        self.inc_pc(1)
        if shortmode:
            addr = self.cs.get() << 8 | self.nextbyte
        else:
            addr = self.get_addr(lo(self.nextbyte))
        if(test):
            self.pc.set(addr)
            self.inc_pc(0)
        else:
            self.inc_pc(1)

    def op_JMR(self):
        opcode = lo(self.nextbyte)
        regno = opcode & bc818x_isa.COND_FLAG_MASK
        neg = opcode & bc818x_isa.COND_NEGATE == bc818x_isa.COND_NEGATE
        test = self.f.get_flag(regno)
        if neg:
            test = not test
        regmode = opcode & bc818x_isa.JMR_REGISTER == bc818x_isa.JMR_REGISTER
        self.inc_pc(1)
        if not regmode:
            addr = self.nextbyte
        else:
            jmrreg = hi(self.nextbyte)
            addr = self.regs[jmrreg].get()
        if addr & 0x80 == 0x80:
            addr = - (addr & 0x7f)
        if(test):
            self.pc.set(self.pc.get() + addr - 1)
            self.inc_pc(0)
        else:
            self.inc_pc(1)

    def stack_fault(self, name, addrs):
        """Stack bounds rule: every stack byte must lie inside memory (0 <= addr < size).

        If not, stop like KIL (PC, registers, SS:SI and memory untouched) and report
        on stderr and in the debug trace. Returns True when the instruction must not run.
        """
        size = self.membus.size
        if all(0 <= a < size for a in addrs):
            return False
        if any(a >= size for a in addrs):
            reason = 'empty stack (read past the top of memory)'
        else:
            reason = 'stack overflow (write below 0x0000)'
        mesg = '{0} at {1:04x}: {2}, CPU stopped'.format(name, self.pc.get(), reason)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True
        return True

    def _PSH(self, val):
        addr = self.get_addr(Bc8183.SI)
        self.membus.write_byte(addr - 1, Bc8183.STACKFRAME_TYPE_PUSH)
        self.membus.write_byte(addr, val)
        addr -= 2
        self.si.set(addr & 0xff)
        self.ss.set((addr & 0xff00) >> 8)

    def _POP(self):
        addr = self.get_addr(Bc8183.SI)
        val = self.membus.read_byte(addr + 2)
        addr += 2
        self.si.set(addr & 0xff)
        self.ss.set((addr & 0xff00) >> 8)
        return val 

    def op_PSH(self):
        addr = self.get_addr(Bc8183.SI)
        if self.stack_fault('PSH', [addr - 1, addr]):
            return
        regno = lo(self.nextbyte)
        val = self.regs[regno].get()
        self._PSH(val)
        self.inc_pc(1)

    def op_POP(self):
        if self.stack_fault('POP', [self.get_addr(Bc8183.SI) + 2]):
            return
        regno = lo(self.nextbyte)
        val = self._POP()
        self.regs[regno].set(val)
        self.inc_pc(1)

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
        addr = self.get_addr(Bc8183.SI)
        if self.stack_fault('CAL', [addr - 2, addr - 1, addr]):
            return
        curraddr = self.pc.get()
        
        opcode = lo(self.nextbyte)
        directmode = opcode & bc818x_isa.CAL_DIRECT == bc818x_isa.CAL_DIRECT
        self.inc_pc(1)
        if(directmode):
            addrhi = self.nextbyte
            self.inc_pc(1)
            addr = (addrhi << 8) | self.nextbyte
        else:
            regno = hi(self.nextbyte)
            addr = self.get_addr(regno)
        
        self.inc_pc(1)
        
        curr = self.pc.get()
        stacktop = self.get_addr(Bc8183.SI)
        self.membus.write_byte(stacktop, curr & 0xff)
        self.membus.write_byte(stacktop - 1, (curr >> 8) & 0xff)
        self.membus.write_byte(stacktop - 2, Bc8183.STACKFRAME_TYPE_CALL)
        stacktop -= 3
        self.si.set(stacktop & 0xff)
        self.ss.set((stacktop & 0xff00) >> 8)

        relmode = opcode & bc818x_isa.CAL_RELATIVE == bc818x_isa.CAL_RELATIVE
        if(relmode):
            if(addr & 0x8000 == 0x8000):
                addr = curraddr - (addr & 0x7fff)
            else:
                addr = curraddr + addr
            addr = addr + 2

        #print(f'{self.pc.get():04x} call to {addr:04x}')
        self.pc.set(addr)
        #self.dumpmem(addr, 0x0008, 4)
        self.inc_pc(0)

    def op_RET(self):
        addr = self.get_addr(Bc8183.SI)
        if self.stack_fault('RET', [addr + 1]):
            return
        frametype = self.membus.read_byte(addr + 1)
        if frametype == Bc8183.STACKFRAME_TYPE_CALL:
            needed = [addr + 2, addr + 3]
        else:
            needed = [addr + 2, addr + 3, addr + 4]
        if self.stack_fault('RET', needed):
            return
        if frametype == Bc8183.STACKFRAME_TYPE_CALL:
            addrhi = self.membus.read_byte(addr + 2)
            addrlo = self.membus.read_byte(addr + 3)
            addr += 3
        elif frametype == Bc8183.STACKFRAME_TYPE_PUSH:
            if self.membus.read_byte(addr + 3) != Bc8183.STACKFRAME_TYPE_PUSH:
                self.ret_stop('single push frame on top of the stack')
                return
            addrhi = self.membus.read_byte(addr + 2)  # two frames type push
            addrlo = self.membus.read_byte(addr + 4)
            addr += 4
        else:
            self.ret_stop('no call or push frame on top of the stack')
            return

        self.si.set(addr & 0xff)
        self.ss.set((addr & 0xff00) >> 8)

        addr = (addrhi << 8) | addrlo
        self.pc.set(addr)
        self.inc_pc(0)

    def ret_stop(self, reason):
        """RET found no frame to return through: stop like KIL (PC, registers, SS:SI, memory untouched)."""
        mesg = 'RET at {0:04x}: {1}, CPU stopped'.format(self.pc.get(), reason)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True

    def op_IN(self):
        opcode = lo(self.nextbyte)
        self.inc_pc(1)
        if opcode & bc818x_isa.IN_REGISTER == bc818x_isa.IN_REGISTER:
            regno1 = hi(self.nextbyte)
            regno2 = lo(self.nextbyte)
            port = self.regs[regno2].get()
        else:
            regno1 = hi(self.nextbyte)
            port = lo(self.nextbyte)
        reg = self.regs[regno1]     # before the port read: a bc8183 stops on a bc8186 register (#215)
        reg.set(self.iobus.read_byte(port))
        self.inc_pc(1)

    def op_OUT(self):
        opcode = lo(self.nextbyte)
        self.inc_pc(1)
        if opcode & bc818x_isa.OUT_REGISTER == bc818x_isa.OUT_REGISTER:
            regno1 = hi(self.nextbyte)
            regno2 = lo(self.nextbyte)
            port = self.regs[regno1].get()
            val = self.regs[regno2].get()
            self.set_flags(regno2, val)
        else:
            regno1 = opcode & bc818x_isa.OUT_PORT_MASK
            port = self.regs[regno1].get()
            val = self.nextbyte
        self.iobus.write_byte(port, val)
        self.inc_pc(1)

    def op_EXT(self):
        opcode = lo(self.nextbyte)
        if opcode not in bc818x_isa.EXT_SUBOPS:
            # The bc8186 frame and block instructions run here, off the jrx path (D-4); a bc8183 has none.
            frame = self.frame_ops.get(opcode)
            if frame is not None:
                self.run_frame(frame, opcode)
                return
            block = self.block_ops.get(opcode)
            if block is not None:
                self.run_frame(block, opcode, 'block')
                return
            # A bc8186 sub-opcode on a CPU that lacks it gets the #299 message (D-4: no wrapper
            # on EXT, the check runs only on this miss path).
            if self.lacking_forms and self.feature_stop():
                return
            mesg = 'EXT at {0:04x}: unknown sub-opcode 0x{1:x}, CPU stopped'.format(self.pc.get(), opcode)
            print(mesg, file=sys.stderr)
            self.print_debug(mesg)
            self.kill = True
            return
        self.inc_pc(1)
        if(opcode == bc818x_isa.EXT_JRX_ADDR):
            testcode = hi(self.nextbyte)
            self.inc_pc(1)
            addr = self.nextbyte
            self.inc_pc(1)
            addr = (addr << 8) | self.nextbyte
            self.inc_pc(1)
        if(opcode == bc818x_isa.EXT_JRX_REG):
            testcode = hi(self.nextbyte)
            regno = lo(self.nextbyte)
            addr = self.get_addr(regno)
            self.inc_pc(1)

        regno = testcode & bc818x_isa.COND_FLAG_MASK
        neg = testcode & bc818x_isa.COND_NEGATE == bc818x_isa.COND_NEGATE
        test = self.f.get_flag(regno)
        if neg:
            test = not test

        if (addr & 0x8000) == 0x8000:
            addr = - (addr & 0x7fff)

        if(test):
            #x = addr
            addr = self.pc.get() + addr - 1
            #print(f'{self.pc.get():04x} {x:04x} JUMP to {addr:04x}')
            self.pc.set(addr)
            self.inc_pc(0)

    def run_frame(self, frame, subop, group='frame'):
        """Run the frame or block instruction at PC; a rejected operand stops the CPU cleanly (PC kept)."""
        start = self.pc.get()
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
        read = self.membus.read_byte
        if kind == bc818x_isa.FRAME_OFFSET_SHORT:
            byte = read(at & 0xffff)
            offset = -(byte & 0x7f) if byte & 0x80 else byte
            after = at + 1
        elif kind == bc818x_isa.FRAME_OFFSET_LONG:
            word = (read(at & 0xffff) << 8) | read((at + 1) & 0xffff)
            offset = -(word & 0x7fff) if word & 0x8000 else word
            after = at + 2
        else:
            byte = read(at & 0xffff)
            if lo(byte):
                raise FrameOperandError(byte)
            if kind == bc818x_isa.FRAME_OFFSET_REG:
                reg = self.frame_registers.get(hi(byte))
                if reg is None:
                    raise FrameOperandError(byte)
                offset = reg.get()
            else:
                pair = self.frame_pairs.get(hi(byte))
                if pair is None:
                    raise FrameOperandError(byte)
                offset = (pair[0].get() << 8) | pair[1].get()
            after = at + 1
        base = (self.xs.get() << 8) | self.xi.get()
        return (base + offset) & 0xffff, after

    def frame_end(self, after):
        self.pc.set(after & 0xffff)
        self.inc_pc(0)

    def frame_mov(self, start):
        """E3 rm [offset]: mov r|pp, #[xsxi+o] and mov #[xsxi+o], r|pp (big-endian words, G6)."""
        byte = self.membus.read_byte((start + 1) & 0xffff)
        number = hi(byte)
        mode = lo(byte)
        if mode & bc818x_isa.FRAME_WORD:
            pair = self.frame_pairs.get(number)
            if pair is None:
                raise FrameOperandError(byte)
        else:
            reg = self.frame_registers.get(number)
            if reg is None:
                raise FrameOperandError(byte)
        addr, after = self.frame_address(mode & bc818x_isa.FRAME_OFFSET_KIND_MASK, start + 2)
        mem = self.membus
        if mode & bc818x_isa.FRAME_WORD:
            if mode & bc818x_isa.FRAME_STORE:
                mem.write_byte(addr, pair[0].get())
                mem.write_byte((addr + 1) & 0xffff, pair[1].get())
            else:
                pair[0].set(mem.read_byte(addr))
                pair[1].set(mem.read_byte((addr + 1) & 0xffff))
        elif mode & bc818x_isa.FRAME_STORE:
            mem.write_byte(addr, reg.get())
        else:
            reg.set(mem.read_byte(addr))
            self.set_flags(number)      # Z/N only for a load into A, like mov a, #pair (D-5)
        self.frame_end(after)

    def frame_addr(self, start):
        """E4 pk [offset]: mov pp, [xsxi+o], the address itself (no memory access, no flags)."""
        byte = self.membus.read_byte((start + 1) & 0xffff)
        pair = self.frame_pairs.get(hi(byte))
        kind = lo(byte)
        if pair is None or kind > bc818x_isa.FRAME_OFFSET_KIND_MASK:
            raise FrameOperandError(byte)
        addr, after = self.frame_address(kind, start + 2)
        pair[0].set(addr >> 8)
        pair[1].set(addr & 0xff)
        self.frame_end(after)

    def frame_const(self, start):
        """E5 wk [offset] ii|hh ll: mov #[xsxi+o], 0xHH|0xHHHH (no flags)."""
        byte = self.membus.read_byte((start + 1) & 0xffff)
        width = hi(byte)
        kind = lo(byte)
        if width not in (0, bc818x_isa.FRAME_CONST_WORD) or kind > bc818x_isa.FRAME_OFFSET_KIND_MASK:
            raise FrameOperandError(byte)
        addr, after = self.frame_address(kind, start + 2)
        mem = self.membus
        if width == bc818x_isa.FRAME_CONST_WORD:
            # Both constant bytes are read before the first write, which may hit the operand itself.
            high = mem.read_byte(after & 0xffff)
            low = mem.read_byte((after + 1) & 0xffff)
            mem.write_byte(addr, high)
            mem.write_byte((addr + 1) & 0xffff, low)
            after += 2
        else:
            mem.write_byte(addr, mem.read_byte(after & 0xffff))
            after += 1
        self.frame_end(after)

    def frame_xsxi(self, start):
        """E6 dp: mov xsxi, pp (d = 0) and mov pp, xsxi (d = 1); no flags."""
        byte = self.membus.read_byte((start + 1) & 0xffff)
        pair = self.xsxi_pairs.get(lo(byte))
        direction = hi(byte)
        if pair is None:
            raise FrameOperandError(byte)
        if direction == bc818x_isa.FRAME_XSXI_SET:
            high, low = pair[0].get(), pair[1].get()
            self.xs.set(high)
            self.xi.set(low)
        elif direction == bc818x_isa.FRAME_XSXI_GET:
            high, low = self.xs.get(), self.xi.get()
            pair[0].set(high)
            pair[1].set(low)
        else:
            raise FrameOperandError(byte)
        self.frame_end(start + 2)

    def block_count(self, start):
        """The count (esei) of the block instruction at `start`, after the check of its operand byte."""
        byte = self.membus.read_byte((start + 1) & 0xffff)
        if byte != bc818x_isa.BLOCK_OPERAND:
            raise FrameOperandError(byte)
        return (self.es.get() << 8) | self.ei.get()

    def block_end(self, start, count):
        """Store the new count. PC stays on the instruction, which is fetched again, until it is 0."""
        self.es.set(count >> 8)
        self.ei.set(count & 0xff)
        self.frame_end(start if count else start + 2)

    @staticmethod
    def step_pair(high, low):
        """Add 1 to a register pair, modulo 64 K; no flags."""
        value = ((high.get() << 8) | low.get()) + 1
        high.set(value >> 8)
        low.set(value & 0xff)

    # The block instructions (#302) move one byte per execution and change no flag. The pairs change
    # only after the byte is written, so after a refused access they describe the rest of the block.
    def block_cpl(self, start):
        """E8 60: cpl esei, one byte from csci to dsdi, both pairs go up."""
        count = self.block_count(start)
        if count:
            mem = self.membus
            mem.write_byte((self.ds.get() << 8) | self.di.get(),
                           mem.read_byte((self.cs.get() << 8) | self.ci.get()))
            self.step_pair(self.cs, self.ci)
            self.step_pair(self.ds, self.di)
            count -= 1
        self.block_end(start, count)

    def block_cpr(self, start):
        """E9 60: cpr esei, the last byte of the block from csci+esei-1 to dsdi+esei-1; csci and dsdi stay."""
        count = self.block_count(start)
        if count:
            count -= 1
            mem = self.membus
            source = (self.cs.get() << 8) | self.ci.get()
            target = (self.ds.get() << 8) | self.di.get()
            mem.write_byte((target + count) & 0xffff, mem.read_byte((source + count) & 0xffff))
        self.block_end(start, count)

    def block_fil(self, start):
        """EA 60: fil esei, one byte `a` to dsdi, dsdi goes up."""
        count = self.block_count(start)
        if count:
            self.membus.write_byte((self.ds.get() << 8) | self.di.get(), self.a.get())
            self.step_pair(self.ds, self.di)
            count -= 1
        self.block_end(start, count)

    def create_instructions(self):
        self.instructions = {
            nibble: getattr(self, 'op_' + name)
            for nibble, name in bc818x_isa.OPCODE_NAMES.items()
        }

    def install_feature_guard(self):
        """Guard the forms of the table that this CPU lacks (#299).

        With no lacking form (every real table today) nothing is installed, so decode costs
        exactly what it did before (D-4). Otherwise only the opcodes whose first byte can start
        a lacking form are wrapped: before such an instruction runs, its bytes are matched
        against the table and a lacking form stops the CPU instead of running.

        A lacking form on an EXT sub-opcode that `op_EXT` does not execute (the bc8186 frame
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
        """True when `form` is an EXT form whose fixed sub-opcode `op_EXT` does not execute."""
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
        start = self.pc.get()
        data = bytearray()
        for offset in range(self.guard_length):
            addr = (start + offset) & 0xffff
            if addr >= self.membus.size:
                break
            data.append(self.membus.read_byte(addr))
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
        self.pc = Register(0xffff)
        self.f = FlagsRegister(0xff)
        self.a = Register(0xff)
        self.ss = Register(0xff, (memsize >> 8) & 0xff)
        self.si = Register(0xff, memsize & 0xff)
        self.ds = Register(0xff)
        self.di = Register(0xff)
        self.cs = Register(0xff)
        self.ci = Register(0xff)
        self.regs = {
            Bc8183.A: self.a,
            Bc8183.CI: self.ci,
            Bc8183.DI: self.di,
            Bc8183.CS: self.cs,
            Bc8183.DS: self.ds,
            Bc8183.F: self.f,
            Bc8183.SI: self.si,
            Bc8183.SS: self.ss,
            Bc8183.PC: self.pc
        }
        if bc818x_isa.CPU_BC8186 in bc818x_isa.cpu_features(self.cpu_name):
            # bc8186 (#215): ES:EI general purpose, XS:XI the frame pointer; reset 0.
            self.ei = Register(0xff)
            self.xi = Register(0xff)
            self.es = Register(0xff)
            self.xs = Register(0xff)
            self.regs[Bc8183.EI] = self.ei
            self.regs[Bc8183.XI] = self.xi
            self.regs[Bc8183.ES] = self.es
            self.regs[Bc8183.XS] = self.xs

    def create_register_tables(self):
        """The tables of the miss paths (#215): never consulted by a bc8183 instruction that runs.

        `extra_address_pairs`: register number -> (high, low) Register of a pair this CPU has beyond
        the bc8183's (either register selects the pair, like `get_addr`). `foreign_registers` and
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
        self.extra_address_pairs = {}
        for name, numbers in own_pairs.items():
            if name not in bc818x_isa.PAIRS:
                pair = (self.regs[numbers[0]], self.regs[numbers[1]])
                for number in numbers:
                    self.extra_address_pairs[number] = pair
        self.frame_ops = {}
        self.frame_registers = {}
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
            self.frame_registers = {own_registers[name]: self.regs[own_registers[name]]
                                    for name in bc818x_isa.FRAME_REGISTER_NAMES}
            self.frame_pairs = self.pair_table(own_pairs, bc818x_isa.FRAME_PAIR_NAMES)
            self.xsxi_pairs = self.pair_table(own_pairs, bc818x_isa.FRAME_XSXI_PAIR_NAMES)

    def pair_table(self, pairs, names):
        """Pair number (its segment register) -> (high, low) Register, for the pairs `names`."""
        return {pairs[name][0]: (self.regs[pairs[name][0]], self.regs[pairs[name][1]]) for name in names}

    def alu_add(self, arg1, arg2):
        val = arg1 + arg2
        self.set_flags_alu(val, *self.add_flags(arg1, arg2, val, 0xff))
        self.a.set(val)

    def alu_sub(self, arg1, arg2):
        val = arg1 - arg2
        self.set_flags_alu(val, *self.sub_flags(arg1, arg2, val, 0xff))
        self.a.set(val)

    def alu_and(self, arg1, arg2):
        val = arg1 & arg2
        self.set_flags_alu(val, 0, 0)
        self.a.set(val)

    def alu_or(self, arg1, arg2):
        val = arg1 | arg2
        self.set_flags_alu(val, 0, 0)
        self.a.set(val)

    def alu_xor(self, arg1, arg2):
        val = arg1 ^ arg2
        self.set_flags_alu(val, 0, 0)
        self.a.set(val)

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
        self.set_flags(Bc8183.A, val)
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, over)
        self.a.set(val)

    def alu_shr(self, arg1, arg2):
        carry = self.shift_right_carry(arg1, arg2, 8)
        val = arg1 >> min(arg2, 8)
        self.set_flags(Bc8183.A, val)
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, 0)
        self.a.set(val)

    def alu_not(self, arg1, arg2):
        val = ~arg1
        self.set_flags_alu(val, 0, 0)
        self.a.set(val)

    def alu_inc(self, arg1, arg2):
        val = arg1 + 1
        self.set_flags_alu(val, *self.add_flags(arg1, 1, val, 0xff))
        self.a.set(val)

    def alu_dec(self, arg1, arg2):
        val = arg1 - 1
        self.set_flags_alu(val, *self.sub_flags(arg1, 1, val, 0xff))
        self.a.set(val)

    def alu_getval16(self,reg):
        return self.get_addr(reg)
    
    def alu_setval16(self, reg, val, carry=None, overflow=None):
        if reg == Bc8183.CS:
            r2 = Bc8183.CI
        elif reg == Bc8183.DS:
            r2 = Bc8183.DI
        elif reg == Bc8183.A:
            r2 = Bc8183.F
        elif reg == Bc8183.ES:
            r2 = Bc8183.EI
        elif reg == Bc8183.XS:
            r2 = Bc8183.XI
        else:
            # The miss path (#215): a bc8186 pair named by its index number (2 = esei, 3 = xsxi), which
            # `get_addr_miss` already read. A bc8183 never gets here: its read stopped on the number.
            hi_reg, lo_reg = self.extra_address_pairs[reg]
            hi_reg.set((val & 0xff00) >> 8)
            lo_reg.set(val & 0xff)
            self.set_flags16(val, carry, overflow)
            return

        self.regs[reg].set((val & 0xff00) >> 8)
        self.regs[r2].set(val & 0xff)
        self.set_flags16(val, carry, overflow)

    def alu_add16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        a = val
        val += arg
        self.alu_setval16(reg, val, *self.add_flags(a, arg, val, 0xffff))

    def alu_sub16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        a = val
        val -= arg
        self.alu_setval16(reg, val, *self.sub_flags(a, arg, val, 0xffff))

    def alu_mul16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        val *= arg
        self.alu_setval16(reg, val, int(val > 0xffff), int(val > 0xffff))

    def alu_zero_divisor16(self):
        # div/mod by zero: destination and Z/N/C stay as they are, the
        # OVERFLOW flag is set for the program to test (jmp/jrx o).
        self.f.set_flag(FlagsRegister.OVERFLOW, 1)

    def alu_div16(self, reg, arg, reg2):
        # The destination is read first, so a pair the CPU lacks stops it even for a zero divisor.
        val = self.alu_getval16(reg)
        if arg == 0:
            self.alu_zero_divisor16()
            return
        val //= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_mod16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        if arg == 0:
            self.alu_zero_divisor16()
            return
        val %= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_inc16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        a = val
        val += 1
        self.alu_setval16(reg, val, *self.add_flags(a, 1, val, 0xffff))

    def alu_dec16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        a = val
        val -= 1
        self.alu_setval16(reg, val, *self.sub_flags(a, 1, val, 0xffff))

    def alu_and16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        val &= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_or16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        val |= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_xor16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        val ^= arg
        self.alu_setval16(reg, val, 0, 0)

    def alu_shl16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        carry, over = self.shift_left_flags(val, arg, 16)
        self.alu_setval16(reg, (val << min(arg, 16)) & 0xffff)
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, over)

    def alu_shr16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        carry = self.shift_right_carry(val, arg, 16)
        self.alu_setval16(reg, val >> min(arg, 16))
        self.f.set_flag(FlagsRegister.CARRY, carry)
        self.f.set_flag(FlagsRegister.OVERFLOW, 0)
    
    def alu_not16(self, reg, arg, reg2):
        val = self.alu_getval16(reg)
        val = ~val
        self.alu_setval16(reg, val, 0, 0)

    def create_arithmetic_and_logical_unit(self):
        self.alu = {
            Bc8183.CLC_ADD: self.alu_add,
            Bc8183.CLC_SUB: self.alu_sub,
            Bc8183.CLC_AND: self.alu_and,
            Bc8183.CLC_OR: self.alu_or,
            Bc8183.CLC_XOR: self.alu_xor,
            Bc8183.CLC_SHL: self.alu_shl,
            Bc8183.CLC_SHR: self.alu_shr,
            Bc8183.CLC_NOT: self.alu_not,
            Bc8183.CLC_INC: self.alu_inc,
            Bc8183.CLC_DEC: self.alu_dec,
        }
        self.alu16 = {
            Bc8183.CLC_ADD16: self.alu_add16,
            Bc8183.CLC_SUB16: self.alu_sub16,
            Bc8183.CLC_MUL16: self.alu_mul16,
            Bc8183.CLC_DIV16: self.alu_div16,
            Bc8183.CLC_MOD16: self.alu_mod16,
            Bc8183.CLC_INC16: self.alu_inc16,
            Bc8183.CLC_DEC16: self.alu_dec16,

            Bc8183.CLC_AND16: self.alu_and16,
            Bc8183.CLC_OR16: self.alu_or16,
            Bc8183.CLC_XOR16: self.alu_xor16,
            Bc8183.CLC_SHL16: self.alu_shl16,
            Bc8183.CLC_SHR16: self.alu_shr16,
            Bc8183.CLC_NOT16: self.alu_not16
        }

    def set_reg(self, regno, val):
        reg = self.registers[regno]
        reg.set(val)

    def get_reg(self, regno):
        reg = self.registers[regno]
        return reg.get()
    
    def process_frame(self, cpustackstart, cpuframetype):
        lastcpustackstart = cpustackstart
        if cpuframetype == Bc8183.STACKFRAME_TYPE_CALL:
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
        cpustackstart = self.get_addr(Bc8183.SS) + 1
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
        opcode = hi(self.nextbyte)
        instruction = self.instructions[opcode]
        try:
            instruction()
        except Exception as error:
            # The miss path only: a valid instruction never gets here (D-10, no per-instruction work).
            if isinstance(error, bc64_mem.MemoryAccessError):
                self.memory_stop(error)
            elif not self.foreign_register_miss(opcode, error):
                mesg = 'exception at {0:04x}'.format(self.pc.get())
                print(mesg)
                self.print_debug(mesg)
                self.print_cpu_stack()
                raise
        if self.debug:
            self.print_context()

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
        mesg = 'MEM at {0:04x}: {1}, CPU stopped'.format(self.pc.get(), error)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.kill = True

    def foreign_register_stop(self, nibble, error):
        """Stop cleanly when the instruction (opcode nibble `nibble`) names a register or pair that
        only a later CPU has (#215, D-10). Returns False for any other exception.

        A register is a miss of `self.regs` (KeyError raised in this module), a pair (by either of its
        numbers) a miss of `get_addr` (ForeignRegisterError). A JMP that is not taken and names a pair
        by its index register's number is no stop: a bc8183 program may hold 2 or 3 in the field of a
        jump it never takes (test_cpu_control), so the JMP falls through as before #215. PC goes back on the instruction: each handler meets the
        register at a fixed number of bytes past its start, before it changes any state, except POP,
        which has moved SS:SI by then: the stop puts it back. So the stop changes nothing but PC
        (back on the instruction) and `kill`."""
        pc = self.pc.get()
        if isinstance(error, ForeignRegisterError):
            if error.index and nibble == bc818x_isa.OP_JMP and not self.jmp_taken(pc - 1):
                self.inc_pc(1)          # PC is on the pair byte (6t pp): finish the not-taken jump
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
            back = 3 if self.membus.read_byte((pc - 3) & 0xffff) == bc818x_isa.OP_CLC << 4 | bc818x_isa.CLC_EXT \
                else 5
        else:
            back = 1
        start = (pc - back) & 0xffff
        if nibble == bc818x_isa.OP_POP:
            addr = self.get_addr(Bc8183.SI) - 2
            self.si.set(addr & 0xff)
            self.ss.set((addr & 0xff00) >> 8)
        mesg = '{0} at {1:04x} names the {2} {3} {4}; {5} CPU stopped'.format(
            bc818x_isa.OPCODE_NAMES[nibble].split('_')[0], start, cpu, kind, name, self.cpu_name)
        print(mesg, file=sys.stderr)
        self.print_debug(mesg)
        self.pc.set(start)
        self.inc_pc(0)
        self.kill = True
        return True

    def jmp_taken(self, at):
        """True when the JMP at `at` jumps on the current flags (the test of `op_JMP`)."""
        opcode = lo(self.membus.read_byte(at & 0xffff))
        test = self.f.get_flag(opcode & bc818x_isa.COND_FLAG_MASK)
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
            self.pc.get(), self.nextbyte))
        self.print_debug("SS: 0x{0:02x} SI: 0x{1:02x}".format(
            self.ss.get(), self.si.get()))
        self.print_debug("A:  0x{0:02x} F:  0b{1:08b}".format(
            self.a.get(), self.f.get()))
        self.print_debug("CS: 0x{0:02x} CI: 0x{1:02x}".format(
            self.cs.get(), self.ci.get()))
        self.print_debug("DS: 0x{0:02x} DI: 0x{1:02x}".format(
            self.ds.get(), self.di.get()))
        self.flush_debug()

    def run(self):
        try:
            self.inc_pc(0)
            self.print_context()
            while not self.kill:
                self.run_next_opcode()
            self.print_debug(f"====================== KILL at {self.pc.get():04x}")
        finally:
            self.flush_debug()

    def runAsync(self):
        self.inc_pc(0)
        self.print_context()
        while not self.kill and not self.env:
            self.run_next_opcode()
