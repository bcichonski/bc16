from dataclasses import dataclass

import os
import sys

# The assembler runs with src/bc81asmc/ first on sys.path: append the parent src/ folder (never
# insert it at the front) so that the shared ISA table is found.
_SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC not in sys.path:
    sys.path.append(_SRC)

import bc818x_isa as isa
import re

from bc81asmc_diag import Diagnostic


class Bc8183:
    """The assembler's view of the ISA: every attribute is a reference to bc818x_isa."""
    A = isa.REG_A
    CI = isa.REG_CI
    DI = isa.REG_DI
    CS = isa.REG_CS
    DS = isa.REG_DS
    F = isa.REG_F
    SI = isa.REG_SI
    SS = isa.REG_SS
    PC = isa.REG_PC

    CLC_ADD = isa.ALU_ADD
    CLC_SUB = isa.ALU_SUB
    CLC_AND = isa.ALU_AND
    CLC_OR  = isa.ALU_OR
    CLC_XOR = isa.ALU_XOR
    CLC_SHL = isa.ALU_SHL
    CLC_SHR = isa.ALU_SHR
    CLC_NOT = isa.ALU_NOT
    CLC_OP_RNO = isa.CLC_REGISTER_FORM
    CLC_INC = isa.ALU_INC
    CLC_DEC = isa.ALU_DEC
    CLC_EXT = isa.CLC_EXT

    CAL_EX_RNO = isa.CAL_RELATIVE
    CAL_EX_I16 = isa.CLR_DIRECT

    CLC_EXT_AR  = isa.ALU16_GROUP_ARITH
    CLC_EXT_BIN = isa.ALU16_GROUP_BINARY

    CLC_EXT_AR_RNO = isa.ALU16_REGISTER_FORM

    NOP     = isa.OP_NOP
    MOVRI8  = isa.OP_MOV_IMM
    MOVRR   = isa.OP_MOV_REG
    MOVRM   = isa.OP_MOV_REG_MEM
    MOVMR   = isa.OP_MOV_MEM_REG
    CLC     = isa.OP_CLC
    JMP     = isa.OP_JMP
    JMR     = isa.OP_JMR
    PSH     = isa.OP_PSH
    POP     = isa.OP_POP
    CAL     = isa.OP_CAL
    RET     = isa.OP_RET
    IN      = isa.OP_IN
    OUT     = isa.OP_OUT
    EXT     = isa.OP_EXT
    KIL     = isa.OP_KIL

    EXT_JRX_ADR = isa.EXT_JRX_ADDR
    EXT_JRX_REG = isa.EXT_JRX_REG

    CLC_ADD16 = isa.ALU16_OPS['add'][1]
    CLC_SUN16 = isa.ALU16_OPS['sub'][1]
    CLC_MUL16 = isa.ALU16_MUL
    CLC_DIV16 = isa.ALU16_DIV
    CLC_MOD16 = isa.ALU16_MOD
    CLC_INC16 = isa.ALU16_OPS['inc'][1]
    CLC_DEC16 = isa.ALU16_OPS['dec'][1]
    CLC_AND16 = isa.ALU16_OPS['and'][1]
    CLC_OR16  = isa.ALU16_OPS['or'][1]
    CLC_XOR16 = isa.ALU16_OPS['xor'][1]
    CLC_SHL16 = isa.ALU16_OPS['shl'][1]
    CLC_SHR16 = isa.ALU16_OPS['shr'][1]
    CLC_NOT16 = isa.ALU16_OPS['not'][1]

    def __init__(self):
        # register and pair names; a pair is its high register, `af` is a (see the CPU)
        self.registers_bin = dict(isa.REGISTERS)
        for name in isa.ALU16_PAIR_NAMES:
            self.registers_bin[name] = isa.PAIR_REGISTER[name]
        self.registers_bin['af'] = isa.PAIR_REGISTER['af']
        # bc8186 (#215): its registers and pairs encode on every --cpu; pass 1 rejects them on a
        # bc8183 (`foreign_names_in`, D-7)
        self.registers_bin.update(isa.BC8186_REGISTERS)
        for name, (high, _) in isa.BC8186_PAIRS.items():
            self.registers_bin[name] = high

        self.registers_str = dict(isa.REGISTER_NAMES_BY_NUMBER)

        self.oper_opcodes = {name: isa.ALU8_OPS[name] for name in isa.ALU8_BINARY_OP_NAMES}

        self.test_opcodes = dict(isa.CONDITIONS)

        self.oper_subcodes = {name: group for name, (group, op) in isa.ALU16_OPS.items()}

        self.oper16_opcodes = {name: op for name, (group, op) in isa.ALU16_OPS.items()}

    def REG2BIN(self, reg : str):
        return self.registers_bin[reg.lower()]

    def BIN2REG(self, reg : int):
        return self.registers_str[reg]

    def OPER2OPCODE(self, oper):
        if oper.endswith("16"):
            return Bc8183.CLC_EXT
        return self.oper_opcodes[oper]
    
    def OPER2SUBCODE(self, oper):
        return (self.oper_subcodes[oper], self.oper16_opcodes[oper])

    def TEST2OPCODE(self, test):
        return self.test_opcodes[test]

ASMCODES = Bc8183()

# The bc8186 register and pair names (#215): accepted only by the forms of 2.4 in the plan, and only with
# --cpu bc8186 (pass 1 rejects any use on a bc8183).
BC8186_REGISTER_NAMES = tuple(isa.BC8186_REGISTERS)
BC8186_PAIR_NAMES = tuple(isa.BC8186_PAIRS)

class LabelName(str):
    """A label name without its colon; `line`/`col` of the reference are kept when known; `pair` is
    PAIR_ABS16/PAIR_HILO for the two halves of one address use (see paired_label_name)."""
    line = 0
    col = 0
    pair = None

def label_name(ref):
    name = LabelName(ref[1:])
    name.line = getattr(ref, 'line', 0)
    name.col = getattr(ref, 'col', 0)
    return name

# How the high and low byte references of one use form a single object-mode fix (--obj, #115):
# `cal :x` and `.db :x` write the address as two adjacent bytes (ABS16); `mov pair, :x` writes the
# high byte in the first mov and the low byte in the second (HILO). A lone hi/lo reference has no pair.
PAIR_ABS16 = 'abs16'
PAIR_HILO = 'hilo'

def paired_label_name(ref, pair):
    """label_name(ref) marked as one `pair` use: the hi and lo references share this one object."""
    name = label_name(ref)
    name.pair = pair
    return name

class NameRef(str):
    """A defined name used where an operand takes a number (#114); `line`/`col` (set by the grammar) are where it was written."""

class RegisterPair(str):
    """Two registers written as one operand (`csci`, `esa`); `regs` holds the two register names the grammar parsed."""
    def __new__(cls, text, regs):
        pair = super().__new__(cls, text)
        pair.regs = tuple(regs)
        return pair

_DECIMAL = re.compile(r'0|[1-9][0-9]*')
_HEX = re.compile(r'0x[0-9a-fA-F]+')
_CHAR = re.compile(r"'(.)'", re.DOTALL)

def hex_or_name(value, digits):
    """`value` as text for __str__: a name as written, a number as 0x with `digits` digits."""
    if isinstance(value, NameRef):
        return str(value)
    return '0x{0:0{1}x}'.format(value, digits)

class CodeContext:
    def __init__(self):
        self.bytes = bytearray()
        self.startaddr = 0
        self.currbyte = None
        self.currhalf = 0
        self.curraddr = 0
        self.errors = []
        self.labels = []
        self.defs = {}
        self.label_addresses = {}
        self.line_records = []
        self.link_names = []
        self.define_table = None
        self.operand_errors = []
        self.warnings = []
        self.line_map = None    # the pre-pass LineMap when the source has parts (A17), else None

    def line_name(self, lineno):
        """How a message names parser line `lineno`: `line L`, or `line L of NAME.basm` in a part."""
        return self.line_map.name(lineno) if self.line_map is not None else 'line {0}'.format(lineno)

    def number(self, ref, bits):
        """The value of a defined name `ref` used as a `bits`-wide operand, or None after recording a positioned
        error in `operand_errors` (undefined, not a number, too big)."""
        line, col = getattr(ref, 'line', 0), getattr(ref, 'col', 0)
        define = self.define_table.lookup(str(ref), line) if self.define_table is not None else None
        if define is None:
            self.operand_errors.append(Diagnostic(line, col, "undefined name '{0}'".format(ref)))
            return None
        text = define.value
        if _DECIMAL.fullmatch(text):
            value = int(text)
        elif _HEX.fullmatch(text):
            value = int(text, 16)
        elif _CHAR.fullmatch(text):
            value = ord(text[1])
        else:
            self.operand_errors.append(Diagnostic(line, col, "'{0}' is not a number: '{1}'".format(ref, text)))
            return None
        if value >= (1 << bits):
            self.operand_errors.append(Diagnostic(line, col,
                "value of '{0}' (0x{1:04x}) does not fit in {2} bits".format(ref, value, bits)))
            return None
        return value
    def operand(self, value, bits):
        """An operand as an int: numbers pass through, a NameRef is resolved (0 after an error, which the
        compile step reports and the line then emits nothing)."""
        if isinstance(value, NameRef):
            return self.number(value, bits) or 0
        return value
    def emit_byte(self, b):
        self.bytes.extend([b])
        self.currbyte = None
        self.currhalf = 0
        self.curraddr += 1
    def emit_byte_at(self, addr, b):
        self.bytes[addr-self.startaddr] = b
    def hi(self, b):
        return (b >> 8) & 0xff
    def lo(self, b):
        return b & 0xff
    def emit_4bit(self, bit4):
        if(self.currhalf == 0):
            self.currbyte = (bit4 & 0xf) << 4
            self.currhalf = 1
        else:
            byte = self.currbyte | (bit4 & 0xf)
            self.emit_byte(byte)
    def set_addr(self, addr):
        self.startaddr = addr
        self.curraddr = addr
    def add_error(self, message):
        self.errors.extend(message)
    def _emit_addr(self, label, type):
        if(self.currhalf == 1):
            raise Exception('cannot calculate label address if byte was halfly emitted')
        self.labels.append(tuple((self.curraddr,label,type)))
        self.emit_byte(0xfa)
        if(type == 'rel15'):
            self.emit_byte(0xfa)
    def emit_lo8addr(self, label):
        self._emit_addr(label, 'lo')
    def emit_hi8addr(self, label):
        self._emit_addr(label, 'hi')
    def emit_rel8addr(self, label):
        self._emit_addr(label, 'lorel')
    def emit_rel15addr(self, label):
        self._emit_addr(label, 'rel15')
    def set_const(self, label, value):
        self.defs[label] = value
    def emit_16bit(self, value):
        self.emit_byte(value >> 8)
        self.emit_byte(value & 0xff)

class Token:
    def __str__(self):
        return "token";
    def emit(self, context):
        pass
    def set_label(self, label):
        self.label = label
        self.label_col = getattr(label, 'col', None)
    def set_comment(self, comment):
        self.comment = comment

@dataclass
class LineComment(Token):
    comment:str
    def __str__(self):
       return self.comment;

class LabelOnly(Token):
    '''A line holding only a label (and maybe a comment): emits no bytes.'''
    def __str__(self):
        return "(label only)"
    def __eq__(self, other):
        return isinstance(other, LabelOnly)
    __hash__ = None

class ImmediateValue(Token):
    def __str__(self):
        return "imm";

@dataclass
class Value4(ImmediateValue):
    value : int
    def __str__(self):
        return "imm4({0:1x})".format(self.value)
    def emit(self, context):
        context.emit_4bit(self.value)

@dataclass
class Value8(ImmediateValue):
    value : int
    def __str__(self):
        return "imm8({0:2x})".format(self.value)
    def emit(self, context):
        context.emit_byte(self.value)

@dataclass
class Value16(ImmediateValue):
    value : int
    def __str__(self):
        return "imm16({0:04x})".format(self.value)
    def emit(self, context):
        context.emit_byte((self.value >> 8) & 0xff)
        context.emit_byte(self.value & 0xff)

class Instruction(Token):
    def __str__(self):
        return "instruction";
    def emit(self, context):
        self.addr = context.curraddr

@dataclass
class NOP(Instruction):
    _ : str
    def __str__(self):
        return "NOP";
    def emit(self, context):
        super().emit(context)
        context.emit_byte(ASMCODES.NOP);

@dataclass
class KIL(Instruction):
    _ : str
    def __str__(self):
        return "KIL";
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.KIL);
        context.emit_4bit(0);

@dataclass
class INC(Instruction):
    _ : str
    def __str__(self):
        return "INC a";
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC);
        context.emit_4bit(ASMCODES.CLC_INC);

# 16-bit register pairs and the implied second pair the CPU derives (bc8183_cpu.py)
PAIR16_IMPLIED = dict(isa.ALU16_IMPLIED_PAIR_NAME)

def check_pair16(reg, reg2=None):
    """Validate the pair operand(s) of a 16-bit instruction before anything is emitted. The immediate and
    one-pair forms (no `reg2`) also take the bc8186 pairs esei and xsxi; the register form keeps the
    bc8183 rule on every CPU (D-9)."""
    if reg2 is None and reg.lower() in BC8186_PAIR_NAMES:
        return
    if reg.lower() not in PAIR16_IMPLIED:
        raise ValueError("'{0}' is not a 16-bit pair (use csci or dsdi)".format(reg))
    if reg2 is not None:
        if reg2.lower() not in PAIR16_IMPLIED:
            raise ValueError("'{0}' is not a 16-bit pair (use csci or dsdi)".format(reg2))
        implied = PAIR16_IMPLIED[reg.lower()]
        if reg2.lower() != implied:
            raise ValueError("second operand must be {0} when the first is {1}".format(implied, reg.lower()))

def reject_af_alu(reg, mnemonic):
    """`af` is not a pair for the 16-bit ALU: the result would overwrite the flags in f (#66)."""
    if reg.lower() == 'af':
        raise ValueError("{0} af is not allowed: the 16-bit result would overwrite the flags in f "
                         "(use a pair csci or dsdi)".format(mnemonic))

def reject_af_incdec(reg, mnemonic):
    if reg.lower() == 'af':
        raise ValueError("{0} af is not allowed: the 16-bit result would overwrite the flags in f "
                         "(use {0} a, or a pair csci or dsdi)".format(mnemonic))

CLR_PAIRS = isa.MEMORY_PAIR_NAMES

def check_pair_target(arg, mnemonic, what):
    """Validate the register-pair operand of `clr`, `cal` and `jmp` before anything is emitted (#67, #160).
    `what` names the value read from the pair ("call offset", "call address", "jump address")."""
    if arg.lower() == 'af':
        raise ValueError("{0} af is not allowed: the {1} would be read from a:f, "
                         "and f holds the flags (use a pair csci, dsdi or sssi)".format(mnemonic, what))
    if arg.lower() not in CLR_PAIRS and (mnemonic == 'clr' or arg.lower() not in BC8186_PAIR_NAMES):
        raise ValueError("'{0}' is not a pair for {1} (use csci, dsdi or sssi)".format(arg, mnemonic))

def check_clr_pair(arg):
    # `clr pair` takes no bc8186 pair (A9 unchanged, #215)
    check_pair_target(arg, 'clr', 'call offset')

def reject_bc8186_register(reg, what):
    """The register operands that keep the bc8183 rule on the bc8186 too (#215: in/out A11, jmr t, r)."""
    if isinstance(reg, str) and not isinstance(reg, NameRef) and reg.lower() in BC8186_REGISTER_NAMES:
        raise ValueError("{0} does not take the bc8186 register {1}".format(what, reg.lower()))

def check_jrx_reg(arg):
    """Validate the register operand of `jrx t, r` before anything is emitted (#160): it names a pair by one register."""
    if arg.lower() in ('a', 'f'):
        raise ValueError("jrx {0} is not allowed: the relative offset would be read from a:f, "
                         "and f holds the flags (use a register of a pair: cs, ds or ss, or ci, di or si)".format(arg))
    if arg.lower() not in JRX_REGS and arg.lower() not in BC8186_PAIR_NAMES:
        raise ValueError("'{0}' is not a register of a pair for jrx (use cs, ds or ss, or ci, di or si)".format(arg))

JRX_REGS = tuple(r for pair in CLR_PAIRS + BC8186_PAIR_NAMES for r in (pair[:2], pair[2:]))

@dataclass
class INC16(Instruction):
    reg : str
    def __str__(self):
        return "INC16 {0}".format(self.reg.upper());
    def emit(self, context):
        reject_af_incdec(self.reg, 'inc')
        check_pair16(self.reg)
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_EXT)
        context.emit_4bit(ASMCODES.CLC_EXT_AR)
        context.emit_4bit(ASMCODES.CLC_INC16)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(0)

@dataclass
class DEC(Instruction):
    _ : str
    def __str__(self):
        return "DEC a";
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC);
        context.emit_4bit(ASMCODES.CLC_DEC);

@dataclass
class DEC16(Instruction):
    reg : str
    def __str__(self):
        return "DEC16 {0}".format(self.reg.upper());
    def emit(self, context):
        reject_af_incdec(self.reg, 'dec')
        check_pair16(self.reg)
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_EXT)
        context.emit_4bit(ASMCODES.CLC_EXT_AR)
        context.emit_4bit(ASMCODES.CLC_DEC16)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(0)

@dataclass
class MOVRI8(Instruction):
    reg : str
    i8  : int
    def __str__(self):
        return "MOV {0}, {1}".format(self.reg, hex_or_name(self.i8, 2));
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.MOVRI8)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_byte(context.operand(self.i8, 8))

@dataclass
class MOVRR(Instruction):
    reg1 : str
    reg2 : str
    def __str__(self):
        return "MOV {0}, {1}".format(self.reg1, self.reg2);
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.MOVRR)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg1))
        context.emit_4bit(ASMCODES.REG2BIN(self.reg2))
        context.emit_4bit(0);

def check_regs(regs, context):
    if regs in BC8186_PAIR_NAMES:
        # bc8186 (#215): mov r, #esei|#xsxi and mov #esei|#xsxi, r
        return ASMCODES.REG2BIN(regs)
    if regs != 'csci' and regs != 'dsdi' \
       and regs != 'sssi':
       context.add_error("{0} unsupported, only #csci, #dsdi or #sssi is allowed")
    if regs == 'csci':
        val = ASMCODES.CS
    elif regs == 'dsdi':
        val = ASMCODES.DS
    elif regs == 'sssi':
        val = ASMCODES.SS
    else:
        raise ValueError('Value {} unsupported'.format(regs))
    return val

@dataclass
class MOVRM(Instruction):
    reg1 : str
    regs2 : str
    def __str__(self):
        return "MOV {0}, #{1}".format(self.reg1, self.regs2);
    def emit(self, context):
        super().emit(context)
        val = check_regs(self.regs2, context)
        context.emit_4bit(ASMCODES.MOVRM)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg1))
        context.emit_4bit(val)
        context.emit_4bit(0);

@dataclass
class MOVMR(Instruction):
    regs1 : str
    reg2 : str
    def __str__(self):
        return "MOV #{0}, {1}".format(self.regs1, self.reg2);
    def emit(self, context):
        super().emit(context)
        val = check_regs(self.regs1, context)
        context.emit_4bit(ASMCODES.MOVMR)
        context.emit_4bit(val)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg2))
        context.emit_4bit(0);

@dataclass
class CLC_A_IMM(Instruction):
    oper : str
    imm : str
    def __str__(self):
        return "{0: <3} {1}".format(self.oper.upper(), hex_or_name(self.imm, 4))
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        opcode = ASMCODES.OPER2OPCODE(self.oper)
        context.emit_4bit(opcode)
        if opcode == ASMCODES.CLC_EXT:
            print("{0} {1} {2}".format(self.oper.upper(), self.imm[0], self.imm[1]))
            (kind, subcode) = ASMCODES.OPER2SUBCODE(self.oper)
            context.emit_4bit(kind)
            context.emit_4bit(subcode)
            context.emit_4bit(ASMCODES.REG2BIN(self.imm[0]))
            context.emit_16bit(self.imm[1])
        else:
            context.emit_byte(context.operand(self.imm, 8))

@dataclass
class CLC_A_R(Instruction):
    oper : str
    reg : str
    def __str__(self):
        return "{0: <3} {1}".format(self.oper.upper(), self.reg)
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_OP_RNO)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(ASMCODES.OPER2OPCODE(self.oper))

@dataclass
class CLC16_R_IMM(Instruction):
    oper : str
    reg : str
    imm : list
    def __str__(self):
        return "{0: <3}16 {2}, {1}".format(self.oper.upper(), hex_or_name(self.imm, 4), self.reg)
    def emit(self, context):
        reject_af_alu(self.reg, self.oper.lower())
        check_pair16(self.reg)
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)  
        context.emit_4bit(ASMCODES.CLC_EXT)
        (kind, subcode) = ASMCODES.OPER2SUBCODE(self.oper)
        context.emit_4bit(kind)
        context.emit_4bit(subcode)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(0)
        # shl/shr take an 8-bit count (the literal form is 0xHH), the other operations a 16-bit value
        context.emit_16bit(context.operand(self.imm, 8 if self.oper in ('shl', 'shr') else 16))


@dataclass
class CLC16_R_R(Instruction):
    oper : str
    reg : str
    reg2 : str
    def __str__(self):
        return "{0: <3}16 {1}, {2}".format(self.oper.upper(), self.reg, self.reg2)
    def emit(self, context):
        reject_af_alu(self.reg, self.oper.lower())
        check_pair16(self.reg, self.reg2)
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_EXT)
        (kind, subcode) = ASMCODES.OPER2SUBCODE(self.oper)
        context.emit_4bit(kind)
        context.emit_4bit(subcode | ASMCODES.CLC_EXT_AR_RNO)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(ASMCODES.REG2BIN(self.reg2))

@dataclass
class JMP(Instruction):
    test : str
    arg : str
    def __str__(self):
        return "JMP {0}, {1}".format(self.test.upper(), self.arg.upper())
    def emit(self, context):
        if not self.arg.startswith(':'):
            check_pair_target(self.arg, 'jmp', 'jump address')
        super().emit(context)
        context.emit_4bit(ASMCODES.JMP)

        if(self.arg.startswith(':')):
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test) | ASMCODES.CLC_OP_RNO)
            context.emit_lo8addr(label_name(self.arg))
        else:
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test))
            context.emit_4bit(0)
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[0:2]))

@dataclass
class JMR(Instruction):
    test : str
    arg : str
    def __str__(self):
        return "JMR {0}, {1}".format(self.test.upper(), self.arg.upper())
    def emit(self, context):
        if not self.arg.startswith(':'):
            reject_bc8186_register(self.arg, 'jmr t, r')
        super().emit(context)
        context.emit_4bit(ASMCODES.JMR)

        if(self.arg.startswith(':')):
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test))
            context.emit_rel8addr(label_name(self.arg))
        else:
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test) | ASMCODES.CLC_OP_RNO)
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[0:2]))
            context.emit_4bit(0)

@dataclass
class JRX(Instruction):
    test : str
    arg : str
    def __str__(self):
        return "JRX {0}, {1}".format(self.test.upper(), self.arg.upper())
    def emit(self, context):
        if not self.arg.startswith(':'):
            check_jrx_reg(self.arg)
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)

        if(self.arg.startswith(':')):
            context.emit_4bit(ASMCODES.EXT_JRX_ADR)
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test))
            context.emit_4bit(0)
            context.emit_rel15addr(label_name(self.arg))
        else:
            context.emit_4bit(ASMCODES.EXT_JRX_REG)
            context.emit_4bit(ASMCODES.TEST2OPCODE(self.test) | ASMCODES.CLC_OP_RNO)
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[0:2]))

@dataclass
class NOT(Instruction):
    _ : str
    def __str__(self):
        return "NOT A"
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_NOT)

@dataclass
class NOT16(Instruction):
    reg : str
    def __str__(self):
        return "NOT16 {0}".format(self.reg.upper())
    def emit(self, context):
        reject_af_alu(self.reg, 'not')
        check_pair16(self.reg)
        super().emit(context)
        context.emit_4bit(ASMCODES.CLC)
        context.emit_4bit(ASMCODES.CLC_EXT)
        context.emit_4bit(ASMCODES.CLC_EXT_BIN)
        context.emit_4bit(ASMCODES.CLC_NOT16)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))
        context.emit_4bit(0)

@dataclass
class PSH(Instruction):
    reg : str
    def __str__(self):
        return 'PSH {0}'.format(self.reg.upper())
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.PSH)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))

@dataclass
class POP(Instruction):
    reg : str
    def __str__(self):
        return 'POP {0}'.format(self.reg.upper())
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.POP)
        context.emit_4bit(ASMCODES.REG2BIN(self.reg))

@dataclass
class CAL(Instruction):
    arg : str
    def __str__(self):
        return 'CAL {0}'.format(self.arg.upper())
    def emit(self, context):
        if not self.arg.startswith(':'):
            check_pair_target(self.arg, 'cal', 'call address')
        super().emit(context)
        context.emit_4bit(ASMCODES.CAL)
        if(self.arg.startswith(':')):
            context.emit_4bit(ASMCODES.CLC_OP_RNO)
            ref = paired_label_name(self.arg, PAIR_ABS16)
            context.emit_hi8addr(ref)
            context.emit_lo8addr(ref)
        else:
            context.emit_4bit(0)
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[0:2]))
            context.emit_4bit(0)

@dataclass
class CLR(Instruction):
    arg : str
    def __str__(self):
        return 'CLR {0}'.format(self.arg.upper())
    def emit(self, context):
        if not self.arg.startswith(':'):
            check_clr_pair(self.arg)
        super().emit(context)
        context.emit_4bit(ASMCODES.CAL)
        if(self.arg.startswith(':')):
            context.emit_4bit(ASMCODES.CAL_EX_I16)
            context.emit_rel15addr(label_name(self.arg))
        else:
            context.emit_4bit(ASMCODES.CAL_EX_RNO)
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[0:2]))
            context.emit_4bit(ASMCODES.REG2BIN(self.arg[2:4]))
        
@dataclass
class RET(Instruction):
    _ : str
    def __str__(self):
        return 'RET'
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.RET)
        context.emit_4bit(0)

@dataclass
class IN(Instruction):
    reg : str
    arg : str
    def __str__(self):
        return "IN {0}, #{1}".format(self.reg.upper(), self.arg)
    def emit(self, context):
        reject_bc8186_register(self.reg, 'in')
        reject_bc8186_register(self.arg, 'in')
        super().emit(context)
        context.emit_4bit(ASMCODES.IN)

        if isinstance(self.arg, NameRef):
            context.emit_4bit(0)
            context.emit_4bit(ASMCODES.REG2BIN(self.reg))
            context.emit_4bit(context.operand(self.arg, 4))
        elif(isinstance(self.arg, str)):
            context.emit_4bit(ASMCODES.CLC_OP_RNO)
            context.emit_4bit(ASMCODES.REG2BIN(self.reg))
            context.emit_4bit(ASMCODES.REG2BIN(self.arg))
        else:
            context.emit_4bit(0)
            context.emit_4bit(ASMCODES.REG2BIN(self.reg))
            context.emit_4bit(self.arg)

@dataclass
class OUT(Instruction):
    reg : str
    arg : str
    def __str__(self):
        return "OUT #{0}, {1}".format(self.reg.upper(), self.arg.upper())
    def emit(self, context):
        reject_bc8186_register(self.reg, 'out')
        reject_bc8186_register(self.arg, 'out')
        super().emit(context)
        context.emit_4bit(ASMCODES.OUT)

        if(isinstance(self.arg, str) and not isinstance(self.arg, NameRef)):
            context.emit_4bit(ASMCODES.CLC_OP_RNO)
            context.emit_4bit(ASMCODES.REG2BIN(self.reg))
            context.emit_4bit(ASMCODES.REG2BIN(self.arg))
        else:
            # out #r, 0xHH -> D r HH: the port register number is a nibble, the value a full byte
            port = ASMCODES.REG2BIN(self.reg)
            if port > isa.OUT_PORT_MASK:
                raise ValueError("out #{0}, 0xHH takes the port in a, ci or di; "
                                 "load the value into a register and use out #{0}, <reg>".format(self.reg.lower()))
            context.emit_4bit(port)
            context.emit_byte(context.operand(self.arg, 8))

# ----------------------------------------------------------------------------------------------------------
# bc8186 frame instructions (#215): `mov` with `#[xsxi+o]` (E3 load/store, E5 constant store), `[xsxi+o]` (E4,
# the address) and `mov xsxi, pp` / `mov pp, xsxi` (E6). The width of a constant is its written digits: an
# offset 0xHH is short, 0xHHHH long; a source 0xHH is a byte, 0xHHHH a word (D-18: no defined names).
# ----------------------------------------------------------------------------------------------------------
# pair name -> its number (the segment register's) for the frame forms, which also take sssi (E6)
FRAME_PAIR_NUMBER = {name: regs[0] for name, regs in isa.pairs_of(isa.CPU_BC8186).items()}
FRAME_NAME_ERROR = "a defined name is not allowed in a frame constant '{0}': write the constant as 0xHH or 0xHHHH"

@dataclass
class FrameLiteral:
    """A frame constant as written: `word` is True for 0xHHHH, False for 0xHH."""
    value : int
    word : bool
    def __str__(self):
        return '0x{0:0{1}x}'.format(self.value, 4 if self.word else 2)

@dataclass
class FrameRef:
    """The frame operand `[base+o]` / `[base-o]` (written with `#` for memory). `offset` is a FrameLiteral, a
    register or pair name (str) or a NameRef (rejected, D-18). `sign` is '' and `offset` None for a bare `#pair`
    (rejected: only xsxi is a base)."""
    base : str
    sign : str
    offset : object
    def __str__(self):
        if self.offset is None:
            return self.base
        return '[{0}{1}{2}]'.format(self.base, self.sign, self.offset)

def frame_offset_kind(ref):
    """Validate the frame operand `ref`; returns its offset kind (isa.FRAME_OFFSET_*)."""
    if ref.offset is None or ref.base != isa.FRAME_BASE_PAIR_NAME:
        raise ValueError("'#{0}' is not a frame operand: only {1} is a base, written #[{1}+o]".format(
            ref.base, isa.FRAME_BASE_PAIR_NAME))
    offset = ref.offset
    if isinstance(offset, NameRef):
        raise ValueError(FRAME_NAME_ERROR.format(offset))
    if isinstance(offset, FrameLiteral):
        limit = isa.FRAME_OFFSET_LONG_MAX if offset.word else isa.FRAME_OFFSET_SHORT_MAX
        if offset.value > limit:
            raise ValueError("frame offset {0}{1} is out of range (-0x{2:0{3}x}..+0x{2:0{3}x})".format(
                ref.sign, offset, limit, 4 if offset.word else 2))
        return isa.FRAME_OFFSET_LONG if offset.word else isa.FRAME_OFFSET_SHORT
    if ref.sign != '+':
        raise ValueError("only + is allowed before the register or pair offset '{0}'".format(offset))
    if offset in isa.FRAME_REGISTER_NAMES:
        return isa.FRAME_OFFSET_REG
    if offset in isa.FRAME_PAIR_NAMES:
        return isa.FRAME_OFFSET_PAIR
    raise ValueError("'{0}' is not a frame offset register (use {1}) or pair (use {2})".format(
        offset, ', '.join(isa.FRAME_REGISTER_NAMES), ', '.join(isa.FRAME_PAIR_NAMES)))

def emit_frame_offset(context, ref, kind):
    """The offset bytes of a validated frame operand: sign-magnitude constants, `r0` / `p0`."""
    offset = ref.offset
    if kind == isa.FRAME_OFFSET_SHORT:
        sign = isa.FRAME_OFFSET_SHORT_SIGN if ref.sign == '-' and offset.value else 0
        context.emit_byte(sign | offset.value)
    elif kind == isa.FRAME_OFFSET_LONG:
        sign = isa.FRAME_OFFSET_LONG_SIGN if ref.sign == '-' and offset.value else 0
        context.emit_16bit(sign | offset.value)
    elif kind == isa.FRAME_OFFSET_REG:
        context.emit_4bit(ASMCODES.REG2BIN(offset))
        context.emit_4bit(0)
    else:
        context.emit_4bit(FRAME_PAIR_NUMBER[offset])
        context.emit_4bit(0)

def frame_data(data):
    """(number, word) of the data register or pair of a frame load or store."""
    if data in isa.FRAME_REGISTER_NAMES:
        return ASMCODES.REG2BIN(data), False
    if data in isa.FRAME_PAIR_NAMES:
        return FRAME_PAIR_NUMBER[data], True
    raise ValueError("'{0}' is not a frame data register (use {1}) or pair (use {2})".format(
        data, ', '.join(isa.FRAME_REGISTER_NAMES), ', '.join(isa.FRAME_PAIR_NAMES)))

@dataclass
class FRAMEMOV(Instruction):
    """E3 rm [offset]: `mov r|pp, #[xsxi+o]` (load) and `mov #[xsxi+o], r|pp` (store)."""
    data : str
    ref : FrameRef
    store : bool
    def __str__(self):
        if self.store:
            return 'MOV #{0}, {1}'.format(self.ref, self.data)
        return 'MOV {0}, #{1}'.format(self.data, self.ref)
    def emit(self, context):
        number, word = frame_data(self.data)
        kind = frame_offset_kind(self.ref)
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)
        context.emit_4bit(isa.EXT_FRAME_MOV)
        context.emit_4bit(number)
        context.emit_4bit((isa.FRAME_STORE if self.store else 0) | (isa.FRAME_WORD if word else 0) | kind)
        emit_frame_offset(context, self.ref, kind)

@dataclass
class FRAMEADDR(Instruction):
    """E4 pk [offset]: `mov pp, [xsxi+o]`, the address (no memory access)."""
    pair : str
    ref : FrameRef
    def __str__(self):
        return 'MOV {0}, {1}'.format(self.pair, self.ref)
    def emit(self, context):
        if self.pair not in isa.FRAME_PAIR_NAMES:
            raise ValueError("'{0}' is not a pair for the frame address (use {1})".format(
                self.pair, ', '.join(isa.FRAME_PAIR_NAMES)))
        kind = frame_offset_kind(self.ref)
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)
        context.emit_4bit(isa.EXT_FRAME_ADDR)
        context.emit_4bit(FRAME_PAIR_NUMBER[self.pair])
        context.emit_4bit(kind)
        emit_frame_offset(context, self.ref, kind)

@dataclass
class FRAMECONST(Instruction):
    """E5 wk [offset] ii|hh ll: `mov #[xsxi+o], 0xHH|0xHHHH`."""
    ref : FrameRef
    value : object
    def __str__(self):
        return 'MOV #{0}, {1}'.format(self.ref, self.value)
    def emit(self, context):
        if isinstance(self.value, NameRef):
            raise ValueError(FRAME_NAME_ERROR.format(self.value))
        kind = frame_offset_kind(self.ref)
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)
        context.emit_4bit(isa.EXT_FRAME_CONST)
        context.emit_4bit(isa.FRAME_CONST_WORD if self.value.word else 0)
        context.emit_4bit(kind)
        emit_frame_offset(context, self.ref, kind)
        if self.value.word:
            context.emit_16bit(self.value.value)
        else:
            context.emit_byte(self.value.value)

@dataclass
class FRAMEXSXI(Instruction):
    """E6 dp: `mov xsxi, pp` (get False) and `mov pp, xsxi` (get True)."""
    pair : str
    get : bool
    def __str__(self):
        if self.get:
            return 'MOV {0}, XSXI'.format(self.pair)
        return 'MOV XSXI, {0}'.format(self.pair)
    def emit(self, context):
        if self.pair not in isa.FRAME_XSXI_PAIR_NAMES:
            raise ValueError("'{0}' is not a pair for mov with xsxi (use {1})".format(
                self.pair, ', '.join(isa.FRAME_XSXI_PAIR_NAMES)))
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)
        context.emit_4bit(isa.EXT_FRAME_XSXI)
        context.emit_4bit(isa.FRAME_XSXI_GET if self.get else isa.FRAME_XSXI_SET)
        context.emit_4bit(FRAME_PAIR_NUMBER[self.pair])

@dataclass
class BLOCK(Instruction):
    """bc8186 block copy or fill with the fixed count pair esei (#302)."""
    mnemonic : str
    subop : int
    def __str__(self):
        return self.mnemonic.upper() + ' ' + isa.BLOCK_COUNT_PAIR_NAME
    def emit(self, context):
        super().emit(context)
        context.emit_4bit(ASMCODES.EXT)
        context.emit_4bit(self.subop)
        context.emit_byte(isa.BLOCK_OPERAND)

def foreign_names_in(node, cpu):
    """The bc8186 register and pair names that the instruction `node` names and the CPU `cpu` lacks (#215, D-7),
    in field order. A label reference and a defined name are no register."""
    own = set(isa.registers_of(cpu)) | set(isa.pairs_of(cpu))
    found = []
    def visit(value):
        if isinstance(value, (FrameRef, FrameLiteral)):
            for name in value.__dataclass_fields__:
                visit(getattr(value, name))
        elif isinstance(value, str) and not isinstance(value, NameRef) and not value.startswith(':'):
            # the operand as parsed: a pair name, else each register it names (`esa` is es + a)
            names = [value] + list(getattr(value, 'regs', ()))
            for name in names:
                if name in BC8186_NAMES and name not in own and name not in found:
                    found.append(name)
                    break
    for name in getattr(node, '__dataclass_fields__', ()):
        visit(getattr(node, name))
    return found

BC8186_NAMES = frozenset(BC8186_REGISTER_NAMES) | frozenset(BC8186_PAIR_NAMES)

class Directive(Token):
    def __str__(self):
        return "directive";

@dataclass
class ORG(Directive):
    value : int
    def __str__(self):
        return ".ORG {0}".format(hex_or_name(self.value, 4));
    def emit(self, context):
        context.set_addr(context.operand(self.value, 16))

@dataclass
class DB(Directive):
    values : list
    def __str__(self):
        return ".DB {0}".format(", ".join(map(lambda x: str(x), self.values)));
    def emit(self, context):
        for val in self.values:
            if hasattr(val, 'part') and hasattr(val, 'label'):
                # hi(:name) / lo(:name): one byte of the label's address
                if val.part == 'hi':
                    context.emit_hi8addr(label_name(val.label))
                else:
                    context.emit_lo8addr(label_name(val.label))
            elif isinstance(val, NameRef):
                context.emit_byte(context.operand(val, 8))
            elif isinstance(val, str):
                if val.startswith(":"):
                    ref = paired_label_name(val, PAIR_ABS16)
                    context.emit_hi8addr(ref)
                    context.emit_lo8addr(ref)
                else:
                    for char in val:
                        context.emit_byte(ord(char))
            else: context.emit_byte(val)

def emit_pair_load(context, regs, load_hi, load_lo):
    """`mov hi, ..` + `mov lo, ..` (4 bytes) for the pair `regs`; the registers come from the parsed
    RegisterPair (a one-letter first register such as `af` splits at its register boundary)."""
    first, second = getattr(regs, 'regs', None) or (regs[0:2], regs[2:])
    context.emit_4bit(ASMCODES.MOVRI8)
    context.emit_4bit(ASMCODES.REG2BIN(first))
    load_hi()
    context.emit_4bit(ASMCODES.MOVRI8)
    context.emit_4bit(ASMCODES.REG2BIN(second))
    load_lo()

@dataclass
class MV(Directive):
    """`mov pp, :label` (the label's high and low byte, one HILO pair use)."""
    regs : str
    lbl : str
    def __str__(self):
        return "MOV {0}, {1}".format(self.regs.upper(), self.lbl)
    def emit(self, context):
        super().emit(context)
        ref = paired_label_name(self.lbl, PAIR_HILO)
        emit_pair_load(context, self.regs, lambda: context.emit_hi8addr(ref), lambda: context.emit_lo8addr(ref))

@dataclass
class MOVPL(MV):
    """The parsed `mov pp, :label`: the `MV` node (own class so the guard tables list it as a `mov` form)."""

@dataclass
class MOVPI16(Directive):
    """`mov pp, 0xHHHH` (or a defined name): `mov hi, 0xHH` + `mov lo, 0xLL`, no fix."""
    regs : str
    i16 : int
    def __str__(self):
        return "MOV {0}, {1}".format(self.regs.upper(), hex_or_name(self.i16, 4))
    def emit(self, context):
        super().emit(context)
        value = context.operand(self.i16, 16)
        emit_pair_load(context, self.regs, lambda: context.emit_byte(context.hi(value)),
                       lambda: context.emit_byte(context.lo(value)))

@dataclass
class DEF(Directive):
    lbl : str
    value : int
    def __str__(self):
        return ".DEF {0}, {1} ;{2}".format(self.lbl.upper(), hex_or_name(self.value, 4), getattr(self, 'comment', ''))
    def emit(self, context):
        super().emit(context)
        context.set_const(self.lbl, context.operand(self.value, 16))
        

@dataclass
class ASSERT(Directive):
    left : str
    op : str
    right : str
    def __str__(self):
        return ".ASSERT {0} {1} {2}".format(self.left, self.op, self.right)
    # emits nothing: evaluated by compile() in pass 2

@dataclass
class GLOBAL(Directive):
    name : str
    def __str__(self):
        return ".GLOBAL {0}".format(self.name)
    # emits nothing in flat mode; object mode (--obj) reads `name`

@dataclass
class EXTERN(Directive):
    name : str
    def __str__(self):
        return ".EXTERN {0}".format(self.name)
    # emits nothing in flat mode; object mode (--obj) reads `name`

@dataclass
class SECT(Directive):
    name : str
    def __str__(self):
        return ".SECT {0}".format(self.name)
    # emits nothing in flat mode; object mode (--obj) reads `name`

def LINE(label, token, comment):
    if label:
        token.set_label(label)
    if comment:
        token.set_comment(comment)
    return token

def LABEL_ONLY(label, comment):
    return LINE(label, LabelOnly(), comment)

def DEBUG(*args):
    i = 0
    for a in args:
       print("arg{}={}".format(i,a))
       i += 1
