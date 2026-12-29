from parsy import forward_declaration, regex, Parser, Result, ParseError, string, seq, letter, digit
from bc_ast import *


def labelled(description, rule):
    """Like parsy's desc, but keep the deepest failure if the rule got past its start.

    An AST node made by the rule gets the rule's start as its position. It is recorded here, and not
    by an extra parser around the rule, so that nested expressions need no more Python stack."""
    @Parser
    def parser(stream, index):
        result = rule(stream, index)
        if not result.status and result.furthest == index:
            return Result.failure(index, description)
        if result.status and isinstance(result.value, Instruction):
            result.value.position = index
        return result
    return parser


chr2int = lambda x: ord(x)
str2int = lambda x: int(x)
hexstr2int = lambda x: int(x, 16)
comment = labelled('comment', regex(r'//[^\r\n]*'))
whitespace = labelled('whitespace', regex(r'[ \t]'))
whitespaces = labelled('whitespaces', regex(r'[ \t]*'))
ignore = whitespaces
sep = whitespace.at_least(1)
nl = labelled('new line', regex(r'(\r\n|\r|\n)'))

lexeme = lambda p: p << ignore
colon = lexeme(string(':'))
comma = lexeme(string(','))
semicolon = lexeme(string(';'))
hash = string('#')
underscore = string('_')
hexprefix = string('0x')
singlequote = string("'")
doublequote = string('"')
assignement = lexeme(string('<-'))
leftbrace = lexeme(string('{'))
rightbrace = lexeme(string('}'))
leftpar = lexeme(string('('))
rightpar = lexeme(string(')'))

ident = lexeme(letter + (letter | digit | underscore).many().concat())
quotedstr = labelled('quoted string', lexeme(doublequote >> regex(r'[^"]*') << doublequote))
anychar = labelled('any single character', regex(r'.'))

decnumber = labelled('byte', regex(r'[1-9][0-9]*|0').map(str2int))
hexnumber = hexprefix >> labelled('hexadecimal digit', regex(r'[0-9a-fA-F]+').map(hexstr2int))
singlechar = labelled('char', lexeme(singlequote >> anychar << singlequote).map(chr2int))

constnumber = labelled("Constant expression", lexeme(hexnumber | decnumber | singlechar).map(EXPRESSION_CONSTANT))

# #260: adjacent string literals are one literal; between two pieces blanks, comments and any number of line breaks
# (blank, comment-only lines). Only joins are this lenient: the D14 operator rule below is unchanged.
JOIN_ERROR = 'only string literals can be joined'
join_gap = r'(?:[ \t]*(?://[^\r\n]*)?(?:\r\n|\r|\n))*[ \t]*'
string_gap = regex(join_gap)
literal_next = regex(join_gap + r'(?=[A-Za-z0-9\'])')
string_next = regex(join_gap + r'(?=")')


def not_before(next_token):
    """Succeeds, consuming nothing, unless `next_token` matches here: then the #260 join error, raised at once
    (a failure would be backtracked over and reported as a generic syntax error far from the literal)."""
    @Parser
    def parser(stream, index):
        match = next_token(stream, index)
        if match.status:
            raise ParseError(frozenset({JOIN_ERROR}), stream, match.index)
        return Result.success(index, None)
    return parser


conststring = labelled("Constant string",
    (seq(quotedstr, (string_gap >> quotedstr).many()).combine(lambda first, rest: first + ''.join(rest))
     << not_before(literal_next)).map(EXPRESSION_CONST_STR))

# B 1.5 / D14: a binary operator may be followed by a line break (and blanks); nowhere else in an expression
binop = lambda p: lexeme(p) << nl.optional() << ignore
unary_operator = lexeme(string('#') | string('!') | string('~'))
binary_factor = binop(string('*') | string('/') | string('%'))
binary_sum = binop(string('+') | string('-'))
binary_shift = binop(string('<<') | string('>>'))
binary_comp = binop(string('<=') | string('>=') | string('>') | string('<'))
binary_eq = binop(string('=') | string('!='))
# '&' and '|' must not take the first character of '&&' / '||' (C precedence, B 1.5)
binary_bitand = binop(regex(r'&(?!&)'))
binary_bitor = binop(regex(r'\|(?!\|)'))
binary_and = binop(string('&&'))
binary_or = binop(string('||'))
expression = forward_declaration()
expression_functioncall = labelled("function call",
    seq(function_name = ident, params = ignore >> leftpar >> ignore >> nl.optional() >> ignore >> expression.sep_by(nl.optional() >> comma << nl.optional()) << ignore << nl.optional() << ignore << rightpar << ignore).combine_dict(EXPRESSION_CALL))
expression_nested = labelled('nested expression', (leftpar >> ignore >> expression << ignore << rightpar))
# #260: an identifier, number or char literal directly before a string literal is the same join error
expression_term = labelled('term expression',
    (expression_nested | conststring | constnumber << not_before(string_next)
     | expression_functioncall | ident << not_before(string_next)).map(EXPRESSION_TERM))
# B 1.5 (C precedence, #18), tightest to loosest, each binary level left-associative:
# unary > * / % > + - > << >> > < <= > >= > = != > & > | > && > ||
expression_unary = forward_declaration()
expression_unary_act = labelled('unary expression', seq(unary_operator, expression_unary).combine(EXPRESSION_UNARY))
expression_unary.become(expression_unary_act | expression_term)
expression_factor = labelled('binary expression factor',
    seq(operand1 = expression_unary, arguments = seq(binary_factor, expression_unary).many()).combine_dict(EXPRESSION_BINARY))
expression_sum = labelled('binary expression sum',
    seq(operand1 = expression_factor, arguments = seq(binary_sum, expression_factor).many()).combine_dict(EXPRESSION_BINARY))
expression_shift = labelled('binary expression shifts',
    seq(operand1 = expression_sum, arguments = seq(binary_shift, expression_sum).many()).combine_dict(EXPRESSION_BINARY))
expression_comparision = labelled('binary expression comparison',
    seq(operand1 = expression_shift, arguments = seq(binary_comp, expression_shift).many()).combine_dict(EXPRESSION_BINARY))
expression_equality = labelled('binary expression equality',
    seq(operand1 = expression_comparision, arguments = seq(binary_eq, expression_comparision).many()).combine_dict(EXPRESSION_BINARY))
expression_bitand = labelled('binary expression bitwise and',
    seq(operand1 = expression_equality, arguments = seq(binary_bitand, expression_equality).many()).combine_dict(EXPRESSION_BINARY))
expression_bitor = labelled('binary expression bitwise or',
    seq(operand1 = expression_bitand, arguments = seq(binary_bitor, expression_bitand).many()).combine_dict(EXPRESSION_BINARY))
expression_and = labelled('binary expression logical and',
    seq(operand1 = expression_bitor, arguments = seq(binary_and, expression_bitor).many()).combine_dict(EXPRESSION_BINARY))
expression_or = labelled('binary expression logical or',
    seq(operand1 = expression_and, arguments = seq(binary_or, expression_and).many()).combine_dict(EXPRESSION_BINARY))
expression.become(expression_or)

type = lexeme(string('word') | string('byte'))
variable_declaration = labelled('variable declaration',
    seq(vartype = type, varname = ident).combine_dict(VARIABLE_DECLARATION))
variable_assignement = labelled('variable assignement',
    seq(varname = ident << assignement, expr = expression).combine_dict(VARIABLE_ASSIGNEMENT))

statement = forward_declaration()
code_block = labelled('code block',
    (leftbrace >> nl.optional() >> ignore >> statement.many() << nl.optional() << ignore << rightbrace << nl.optional()).map(CODE_BLOCK))
statement_comment = labelled('comment', comment.map(STATEMENT_COMMENT))
statement_expression = expression << semicolon << nl.optional()
statement_variables = (variable_declaration | variable_assignement) << semicolon << nl.optional()
statement_ifelse = labelled('if else statement',
    seq(expr = lexeme(string('if')) >> leftpar >> expression << rightpar << nl.optional(), code = ignore >> code_block << nl.optional(), last = (lexeme(string('else')) >> nl.optional() >> (code_block | statement)).optional()).combine_dict(STATEMENT_IFELSE))
statement_while = labelled('while statement',
    seq(expr = lexeme(string('while')) >> leftpar >> expression << rightpar << nl.optional(), code = ignore >> code_block).combine_dict(STATEMENT_WHILE))
statement_return = labelled('return statement',
    (lexeme(string('return')) >> expression << semicolon << nl.optional()).map(STATEMENT_RETURN))
statement_asm_text = labelled('asm statement',
    (lexeme(string('asm')) >> quotedstr << semicolon << nl.optional()).map(STATEMENT_ASM))
# raw-byte form: 'asm', a blank, then items up to ',' / ';' (validated in the node); not 'asm "..."', 'asm;' or 'asmfoo'
asm_item = regex(r'[^,;\r\n]*').map(str.strip)
statement_asm_raw = labelled('raw asm statement',
    (regex(r'asm(?=[ \t]+[^"; \t\r\n])') >> ignore >> asm_item.sep_by(string(',')) << semicolon << nl.optional()).map(STATEMENT_ASM_RAW))
statement_asm = statement_asm_text | statement_asm_raw
statement.become(ignore >> (statement_variables | statement_ifelse | statement_while | statement_return | statement_asm | statement_expression | statement_comment) << nl.optional())
function_params = variable_declaration.sep_by(comma)
function_declaration = labelled("function declaration",
    seq(return_type = type, function_name = ident, params = leftpar >> function_params << rightpar << semicolon.optional() << nl.optional() << ignore, \
        star = lexeme(string('***')).optional() << semicolon.optional() << nl.optional() << ignore, code = nl.optional() >> ignore >> code_block.optional()) \
        .combine_dict(FUNCTION_DECLARATION))
globalvar_declaration = labelled("global variable declaration", variable_declaration)

global_item = function_declaration | globalvar_declaration

program = labelled("b program", global_item.many().map(PROGRAM))