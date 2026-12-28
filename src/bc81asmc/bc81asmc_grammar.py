import re
from functools import reduce
from parsy import regex, Parser, Result, string, seq, letter, digit
from bc81asmc_ast import *
from bc81asmc_ast import isa
from bc81asmc_diag import line_col_at

@Parser
def pos(stream, index):
  # zero-width: the 1-based (line, column) of the current position
  return Result.success(index, line_col_at(stream, index))

class SourceName(str):
  # a label name or label reference; `line`/`col` are plain attributes, equality is that of str
  line = 0
  col = 0

def sourcename(position, text):
  name = SourceName(text)
  name.line, name.col = position
  return name

hexstr2int = lambda x: int(x, 16)
comment = regex(r';[^\r\n]*').desc('comment')
whitespace = regex(r'[ \t]').desc('whitespace')
whitespaces = regex(r'[ \t]*').desc('whitespaces')
ignore = whitespaces
sep = whitespace.at_least(1)
nl = regex(r'(\r\n|\r|\n)').desc('new line')

lexeme = lambda p: p << ignore
colon = lexeme(string(':'))
comma = lexeme(string(','))
hash = string('#')
underscore = string('_')
hexprefix = string('0x')
accumulator = string('a').desc('accumulator')
quote = string("'")

ident = (letter | underscore) + (letter | digit | underscore).many().concat()
quotedstr = lexeme(quote >> regex(r"[^']*") << quote).desc('quoted string')
labelstr = lexeme(seq(pos, colon + ident).combine(sourcename)).desc('label string')

heximm4 = lexeme(
  (hexprefix >> regex(r'[0-9a-fA-F]'))
  .map(hexstr2int)
  .desc('hex immediate 4bit value')
)

heximm16 = lexeme(
  (hexprefix >> regex(r'[0-9a-fA-F]{4}'))
  .map(hexstr2int)
  .desc('hex immediate 16bit value')
)

heximm8 = lexeme(
  (hexprefix >> regex(r'[0-9a-fA-F]{2}'))
  .map(hexstr2int)
  .desc('hex immediate 8bit value')
)

heximm16 = lexeme(
  (hexprefix >> regex(r'[0-9a-fA-F]{4}'))
  .map(hexstr2int)
  .desc('hex immediate 16bit value')
)

_NAME_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
# the bc8186 names are reserved on every --cpu (#215, D-7)
_RESERVED = frozenset(isa.REGISTER_NAMES) | frozenset(isa.PAIR_NAMES) \
    | frozenset(isa.BC8186_REGISTERS) | frozenset(isa.BC8186_PAIRS)

@Parser
def _defname(stream, index):
  # a whole B identifier that is not a register or pair name: a #define'd name in a numeric operand
  match = _NAME_RE.match(stream, index)
  if not match or match.group() in _RESERVED:
    return Result.failure(index, 'defined name')
  ref = NameRef(match.group())
  ref.line, ref.col = line_col_at(stream, index)
  return Result.success(match.end(), ref)

defname = lexeme(_defname).desc('defined name')

# a numeric operand: the literal, or a defined name (resolved when the line is encoded)
imm4 = heximm4 | defname
imm8 = heximm8 | defname
imm16 = heximm16 | defname

def one_of(names):
  # alternatives in the order given: the first name that matches wins
  return reduce(lambda left, right: left | right, (string(name) for name in names))

# the bc8183 names, then the bc8186 ones (#215; pass 1 rejects them with --cpu bc8183)
_REGISTER_NAMES = isa.REGISTER_NAMES + tuple(isa.BC8186_REGISTERS)

def split_registers(text):
  # the two registers that a whole identifier names as an operand, or None: any two bc8183 registers (`csci`, `af`)
  # or a bc8186 pair (`esei`, `xsxi`). A bc8186 register in any other spelling (`esci`, `esa`) is no pair but a
  # name, as before #215: defined names keep working (D-18) and `mov esa, :x` is no bc8186 instruction (D-7).
  if text in isa.BC8186_PAIRS:
    return (text[:2], text[2:])
  for first in isa.REGISTER_NAMES:
    if text.startswith(first) and text[len(first):] in isa.REGISTER_NAMES:
      return (first, text[len(first):])
  return None

def _whole_name(accept, what):
  # a whole identifier that `accept` maps to an operand (None: no match): a register is never the prefix of a
  # longer name (`eic` is a name, not `ei` + `c`; #215, D-18)
  @Parser
  def parser(stream, index):
    match = _NAME_RE.match(stream, index)
    value = accept(match.group()) if match else None
    if value is None:
      return Result.failure(index, what)
    return Result.success(match.end(), value)
  return parser.desc(what)

paramreg = _whole_name(lambda name: name if name in _REGISTER_NAMES else None, 'register name')

_RESERVED_PAIRS = frozenset(isa.PAIR_NAMES) | frozenset(isa.BC8186_PAIRS)

def _register_pair(name):
  regs = split_registers(name)
  return RegisterPair(name, regs) if regs else None

# two registers written as one name; the result keeps the registers it names (for the --cpu check, D-7)
paramreg2 = _whole_name(_register_pair, 'two registers')
# the source pair of `mov xsxi, pp`: a pair name proper (`af`, `csci`), not any two registers in a row; `aci` may be
# a defined name and then falls through to the immediate form (`mov xsxi, aci` loads xsxi; #300)
xsxisource = _whole_name(lambda name: _register_pair(name) if name in _RESERVED_PAIRS else None, 'two registers')
# the frame base pair as a whole word: `xsxiValue` is a defined name, not `xsxi` and `Value`
framebase = _whole_name(lambda name: name if name == isa.FRAME_BASE_PAIR_NAME else None, 'frame base pair')

# bc8186 frame operands (#215): `[pair+o]` / `[pair-o]`, written `#[...]` for memory. A literal keeps its written
# width (0xHH or 0xHHHH, D-18); the longer literal and the pair come first.
framelit16 = (hexprefix >> regex(r'[0-9a-fA-F]{4}')).map(lambda t: FrameLiteral(int(t, 16), True))
framelit8 = (hexprefix >> regex(r'[0-9a-fA-F]{2}')).map(lambda t: FrameLiteral(int(t, 16), False))
framelit = framelit16 | framelit8
# a defined name (D-18 error) before the registers
frameoffset = framelit | _defname | paramreg2 | paramreg
framebracket = seq(string('[') >> paramreg2, string('+') | string('-'), frameoffset << string(']'))\
    .combine(FrameRef).desc('frame operand [xsxi+o]')
# a bare `#pair` as a word's memory operand parses too, so that `mov csci, #dsdi` gets its own error
framemem = hash >> (framebracket | paramreg2.map(lambda pair: FrameRef(pair, '', None)))
framevalue = lexeme(framelit | _defname).desc('frame constant 0xHH or 0xHHHH')

class HiLoRef(SourceName):
  # a `hi(:name)` / `lo(:name)` .db operand: text is the operand as written normalised, `part` is
  # 'hi' or 'lo', `label` the :name reference (with its own line/col)
  part = 'hi'
  label = None

def hilo_ref(part, label):
  ref = HiLoRef('{0}({1})'.format(part, label))
  ref.part = part
  ref.label = label
  ref.line, ref.col = label.line, label.col
  return ref

hiloref = lexeme(seq(
  string('hi') | string('lo'),
  lexeme(string('(')) >> lexeme(seq(pos, colon + ident).combine(sourcename)) << string(')')
).combine(hilo_ref)).desc('hi(:label) or lo(:label)')

paramdb = lexeme(hiloref | labelstr | quotedstr | imm8)

mNOP = lexeme(string('nop')).map(NOP).desc('nop instruction')
mINC = lexeme(string('inc') >> sep >> accumulator)\
    .map(INC)\
    .desc('inc instruction')

mINC16 = lexeme(string('inc') >> sep >> paramreg2)\
    .map(INC16)\
    .desc('inc16 instruction')

mDEC = lexeme(string('dec') >> sep >> accumulator)\
    .map(DEC)\
    .desc('dec instruction')

mDEC16 = lexeme(string('dec') >> sep >> paramreg2)\
    .map(DEC16)\
    .desc('dec16 instruction')

mNOT = lexeme(string('not') >> sep >> accumulator)\
    .map(NOT)\
    .desc('not instruction')

mNOT16 = lexeme(string('not') >> sep >> paramreg2)\
    .map(NOT16)\
    .desc('not16 instruction')

mMOVri8 = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg << comma),
            imm8
        ).combine(MOVRI8)
    )\
    .desc('mov r,i8 instruction')
mMOVrr = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg << comma),
            paramreg
        ).combine(MOVRR)
    )\
    .desc('mov r,r instruction')
mMOVrm = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg << comma),
            hash >> paramreg2
        ).combine(MOVRM)
    )\
    .desc('mov r,#r instruction')
mMOVmr = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(hash >> paramreg2 << comma),
            paramreg
        ).combine(MOVMR)
    )\
    .desc('mov #r,r instruction')

mMOVrf = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme((paramreg2 | paramreg) << comma),
            lexeme(framemem)
        ).combine(lambda data, ref: FRAMEMOV(data, ref, False))
    )\
    .desc('mov r,#[xsxi+o] instruction')
mMOVfi = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(hash >> framebracket << comma),
            framevalue
        ).combine(FRAMECONST)
    )\
    .desc('mov #[xsxi+o],i instruction')
mMOVfr = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(hash >> framebracket << comma),
            lexeme(paramreg2 | paramreg)
        ).combine(lambda ref, data: FRAMEMOV(data, ref, True))
    )\
    .desc('mov #[xsxi+o],r instruction')
mMOVra = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg2 << comma),
            lexeme(framebracket)
        ).combine(FRAMEADDR)
    )\
    .desc('mov pp,[xsxi+o] instruction')
mMOVxp = \
    lexeme(string('mov') >> sep >> lexeme(framebase) >> comma >> lexeme(xsxisource))\
    .map(lambda pair: FRAMEXSXI(pair, False))\
    .desc('mov xsxi,pp instruction')
mMOVpx = \
    lexeme(string('mov') >> sep >> lexeme(paramreg2) << comma << lexeme(framebase))\
    .map(lambda pair: FRAMEXSXI(pair, True))\
    .desc('mov pp,xsxi instruction')

mADDi8 = \
    lexeme(string('add') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('add', x))\
    .desc('add i8 instruction')

mADDr = \
    lexeme(string('add') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('add', x))\
    .desc('add r instruction')

mSUBi8 = \
    lexeme(string('sub') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('sub', x))\
    .desc('sub i8 instruction')

mSUBr = \
    lexeme(string('sub') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('sub', x))\
    .desc('sub r instruction')

mANDi8 = \
    lexeme(string('and') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('and', x))\
    .desc('and i8 instruction')

mANDr = \
    lexeme(string('and') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('and', x))\
    .desc('and r instruction')

mORi8 = \
    lexeme(string('or') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('or', x))\
    .desc('or i8 instruction')

mORr = \
    lexeme(string('or') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('or', x))\
    .desc('or r instruction')

mXORi8 = \
    lexeme(string('xor') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('xor', x))\
    .desc('xor i8 instruction')

mXORr = \
    lexeme(string('xor') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('xor', x))\
    .desc('xor r instruction')

mSHLi8 = \
    lexeme(string('shl') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('shl', x))\
    .desc('shl i8 instruction')

mSHLr = \
    lexeme(string('shl') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('shl', x))\
    .desc('shl r instruction')

mSHRi8 = \
    lexeme(string('shr') >> sep >> imm8)\
    .map(lambda x: CLC_A_IMM('shr', x))\
    .desc('shr i8 instruction')

mSHRr = \
    lexeme(string('shr') >> sep >> paramreg)\
    .map(lambda x: CLC_A_R('shr', x))\
    .desc('shr r instruction')

mADD16i16 = \
    lexeme(string('add') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('add', x[0], x[1]))\
    .desc('add16 i16 instruction')

mADD16r = \
    lexeme(string('add') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('add', x[0], x[1]))\
    .desc('add16 rr instruction')

mSUB16i16 = \
    lexeme(string('sub') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('sub', x[0], x[1]))\
    .desc('sub16 i16 instruction')

mSUB16r = \
    lexeme(string('sub') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('sub', x[0], x[1]))\
    .desc('sub16 rr instruction')

mMUL16i16 = \
    lexeme(string('mul') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('mul', x[0], x[1]))\
    .desc('mul16 i16 instruction')

mMUL16r = \
    lexeme(string('mul') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('mul', x[0], x[1]))\
    .desc('mul16 rr instruction')

mDIV16i16 = \
    lexeme(string('div') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('div', x[0], x[1]))\
    .desc('div16 i16 instruction')

mDIV16r = \
    lexeme(string('div') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('div', x[0], x[1]))\
    .desc('div16 rr instruction')

mMOD16i16 = \
    lexeme(string('mod') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('mod', x[0], x[1]))\
    .desc('mod16 i16 instruction')

mMOD16r = \
    lexeme(string('mod') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('mod', x[0], x[1]))\
    .desc('mod16 rr instruction')

mAND16i16 = \
    lexeme(string('and') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('and', x[0], x[1]))\
    .desc('and16 i16 instruction')

mAND16r = \
    lexeme(string('and') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('and', x[0], x[1]))\
    .desc('and16 rr instruction')

mOR16i16 = \
    lexeme(string('or') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('or', x[0], x[1]))\
    .desc('or16 i16 instruction')

mOR16r = \
    lexeme(string('or') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('or', x[0], x[1]))\
    .desc('or rr instruction')

mXOR16i16 = \
    lexeme(string('xor') >> sep >> seq(paramreg2, comma >> imm16))\
    .map(lambda x: CLC16_R_IMM('xor', x[0], x[1]))\
    .desc('xor16 i16 instruction')

mXOR16r = \
    lexeme(string('xor') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('xor', x[0], x[1]))\
    .desc('xor rr instruction')

mSHL16i8 = \
    lexeme(string('shl') >> sep >> seq(paramreg2, comma >> imm8))\
    .map(lambda x: CLC16_R_IMM('shl', x[0], x[1]))\
    .desc('shl16 i8 instruction')

mSHL16r = \
    lexeme(string('shl') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('shl', x[0], x[1]))\
    .desc('shl16 r2 instruction')

mSHR16i8 = \
    lexeme(string('shr') >> sep >> seq(paramreg2, comma >> imm8))\
    .map(lambda x: CLC16_R_IMM('shr', x[0], x[1]))\
    .desc('shr16 i8 instruction')

mSHR16r = \
    lexeme(string('shr') >> sep >> seq(paramreg2, comma >> paramreg2))\
    .map(lambda x: CLC16_R_R('shr', x[0], x[1]))\
    .desc('shr16 r instruction')

logictest = lexeme(one_of(isa.CONDITION_NAMES))

labelarg = seq(pos, colon + ident).combine(sourcename)
jmpregargs = paramreg2

jmpaddrarg = lexeme(jmpregargs | labelarg)
jmraddrarg = lexeme(paramreg | labelarg)
# `jrx t, r` names a pair by one register; the bc8186 pairs may also be written whole (#215: `jrx z, esei`, encoded
# as the pair's segment register like every pair).
jrxaddrarg = lexeme(_whole_name(lambda name: name if name in isa.BC8186_PAIRS else None, 'pair name')
                    | paramreg | labelarg)

mJMP = \
    lexeme(seq(
        string('jmp') >> sep >> logictest << comma,
        jmpaddrarg).combine(JMP))\
    .desc('jmp instruction') 

mJMR = \
    lexeme(seq(
        string('jmr') >> sep >> logictest << comma,
        jmraddrarg).combine(JMR))\
    .desc('jmr instruction')

mJRX = \
    lexeme(seq(
        string('jrx') >> sep >> logictest << comma,
        jrxaddrarg).combine(JRX))\
    .desc('jrx instruction')

mPSH = lexeme(string('psh') >> sep >> paramreg)\
    .map(PSH)\
    .desc('psh instruction')

mPOP = lexeme(string('pop') >> sep >> paramreg)\
    .map(POP)\
    .desc('pop instruction')

mCAL = lexeme(string('cal') >> sep >> jmpaddrarg)\
    .map(CAL)\
    .desc('cal instruction')

mCLR = lexeme(string('clr') >> sep >> jmpaddrarg)\
    .map(CLR)\
    .desc('calr instruction');

mRET = lexeme(string('ret'))\
    .map(RET)\
    .desc('ret instruction')

inreg = lexeme(hash >> (imm4 | paramreg))

outreg = lexeme(imm8 | paramreg)

mIN = \
    lexeme(seq(
        string('in') >> sep >> paramreg << comma << ignore,
        inreg).combine(IN))\
    .desc('in instruction')

mOUT = \
    lexeme(seq(
        string('out') >> sep >> hash >> paramreg << comma << ignore,
        outreg).combine(OUT))\
    .desc('out instruction')

mKIL = lexeme(string('kil'))\
        .map(KIL)\
        .desc('kil instruction')

def block_instruction(name, subop):
  pair = isa.BLOCK_COUNT_PAIR_NAME
  # Check the end here so an extra operand also gets a diagnostic naming the count pair.
  space = regex(r'[ \t]+').desc('space and ' + pair)
  end = regex(r'(?=[;\r\n]|$)').desc('end of instruction after ' + pair)
  return (string(name) << space << lexeme(string(pair)) << end).map(lambda op: BLOCK(op, subop))

mCPL = block_instruction('cpl', isa.EXT_BLOCK_CPL)
mCPR = block_instruction('cpr', isa.EXT_BLOCK_CPR)
mFIL = block_instruction('fil', isa.EXT_BLOCK_FIL)

mCLC = mADD16r | mADD16i16 | mSUB16r | mSUB16i16 | mMUL16r | mMUL16i16 | mDIV16r | mDIV16i16 | mMOD16r | mMOD16i16 | \
       mAND16i16 | mAND16r | mOR16i16 | mOR16r | \
       mXOR16i16 | mXOR16r | mSHL16i8 | mSHL16r | mSHR16i8 | mSHR16r | \
       mADDi8 | mADDr | mSUBi8 | mSUBr | mANDi8 | mANDr | mORi8 | mORr | \
       mXORi8 | mXORr | mSHLi8 | mSHLr | mSHRi8 | mSHRr

# the pair loads are two `mov` instructions, no ISA form of their own: named p* so the form-table guards skip them
pMovLabel = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg2 << comma),
            lexeme(labelarg)
        ).combine(MOVPL)
    )\
    .desc('mov pp,:label instruction')
pMovImm16 = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(paramreg2 << comma),
            imm16
        ).combine(MOVPI16)
    )\
    .desc('mov pp,i16 instruction')

dORG = (lexeme(string('.org')) >> imm16)\
    .map(ORG)\
    .desc('.org directive')

dDB  = (lexeme(string('.db')) >> paramdb.sep_by(comma))\
    .map(DB)\
    .desc('.db directive')

dDEF = lexeme(seq(lexeme(string('.def')) >> lexeme(seq(pos, ident).combine(sourcename)) << comma,
            imm16).combine(DEF))\
        .desc('.def directive')

class Literal(str):
  # a hex literal operand of .assert as written; `value` is its integer value
  value = 0

def literal(text):
  lit = Literal(text)
  lit.value = int(text, 16)
  return lit

assertoperand = lexeme(labelstr | regex(r'0x[0-9a-fA-F]{4}').map(literal) | regex(r'0x[0-9a-fA-F]{2}').map(literal) | defname)\
    .desc('label or hex literal')
assertop = lexeme(string('<=') | string('>=') | string('!=') | string('<') | string('>') | string('='))\
    .desc('comparison operator')
dASSERT = lexeme(seq(lexeme(string('.assert')) >> assertoperand, assertop, assertoperand).combine(ASSERT))\
        .desc('.assert directive')

dnamed = lexeme(seq(pos, ident).combine(sourcename))
dGLOBAL = (lexeme(string('.global')) >> dnamed).map(GLOBAL).desc('.global directive')
dEXTERN = (lexeme(string('.extern')) >> dnamed).map(EXTERN).desc('.extern directive')
dSECT = (lexeme(string('.sect')) >> dnamed).map(SECT).desc('.sect directive')

# mINC16/mDEC16 before mINC/mDEC: `inc a` would otherwise match the prefix of `inc af`
# the bc8186 frame forms (#215) after mMOVrm (`mov a, #dsdi`) and before mMOVmr (`mov #dsdi, a`); the constant
# store before the register store; `mov xsxi, pp` before `mov pp, xsxi`
mnemonic = mNOP | mINC16 | mDEC16 | mINC | mDEC | mNOT16 | mNOT | mMOVri8 | mMOVrr | mMOVrm | \
           mMOVrf | mMOVfi | mMOVfr | mMOVra | mMOVxp | mMOVpx | pMovLabel | pMovImm16 | mMOVmr | \
           mCLC | mJMP | mJMR | mKIL | mCAL | mCLR | mRET | mIN | mOUT | mPSH | mPOP | mJRX | mCPL | mCPR | mFIL
directive = dORG | dDB | dDEF | dASSERT | dGLOBAL | dEXTERN | dSECT
label = lexeme(seq(pos, ident << colon).combine(sourcename))
instruction = mnemonic | directive
linecomment = (ignore >> comment).map(LineComment)

def positioned(node_parser):
  # attaches `lineno` (1-based), `col` (1-based, first non-blank character) and `source` (the
  # line as written, stripped) as plain attributes
  @Parser
  def parser(stream, index):
    result = node_parser(stream, index)
    if not result.status:
      return result
    node = result.value
    node.lineno, node.col = line_col_at(stream, index)
    node.source = stream[index:result.index].strip()
    return result
  return parser

line = (ignore >> positioned(
    comment.map(LineComment) |
    seq(label.optional(), instruction, comment.optional()).combine(LINE) |
    seq(label, comment.optional()).combine(LABEL_ONLY))) << nl
program = Parser.many(line)
