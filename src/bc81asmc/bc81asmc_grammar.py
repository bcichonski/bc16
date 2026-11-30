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
_RESERVED = frozenset(isa.REGISTER_NAMES) | frozenset(isa.PAIR_NAMES)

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

paramreg = one_of(isa.REGISTER_NAMES).desc('register name')

paramreg2 = (paramreg * 2).concat().desc('two registers')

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
            hash >> (paramreg * 2).concat()
        ).combine(MOVRM)
    )\
    .desc('mov r,#r instruction')
mMOVmr = \
    lexeme(string('mov') >> sep >>
        seq(
            lexeme(hash >> (paramreg * 2).concat() << comma),
            paramreg
        ).combine(MOVMR)
    )\
    .desc('mov #r,r instruction')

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
        jmraddrarg).combine(JRX))\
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

mCLC = mADD16r | mADD16i16 | mSUB16r | mSUB16i16 | mMUL16r | mMUL16i16 | mDIV16r | mDIV16i16 | mMOD16r | mMOD16i16 | \
       mAND16i16 | mAND16r | mOR16i16 | mOR16r | \
       mXOR16i16 | mXOR16r | mSHL16i8 | mSHL16r | mSHR16i8 | mSHR16r | \
       mADDi8 | mADDr | mSUBi8 | mSUBr | mANDi8 | mANDr | mORi8 | mORr | \
       mXORi8 | mXORr | mSHLi8 | mSHLr | mSHRi8 | mSHRr

dORG = (lexeme(string('.org')) >> imm16)\
    .map(ORG)\
    .desc('.org directive')

dDB  = (lexeme(string('.db')) >> paramdb.sep_by(comma))\
    .map(DB)\
    .desc('.db directive')

dMV  = lexeme(seq(lexeme(string('.mv')) >> lexeme(paramreg2) << comma,
            labelarg).combine(MV))\
        .desc('.mv directive')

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
mnemonic = mNOP | mINC16 | mDEC16 | mINC | mDEC | mNOT16 | mNOT | mMOVri8 | mMOVrr | mMOVrm | mMOVmr | \
           mCLC | mJMP | mJMR | mKIL | mCAL | mCLR | mRET | mIN | mOUT | mPSH | mPOP | mJRX
directive = dORG | dDB | dMV | dDEF | dASSERT | dGLOBAL | dEXTERN | dSECT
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
