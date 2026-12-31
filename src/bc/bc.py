import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
import bc_log
import bc_ir
import bc_tok
from bc_source import Location, SourceMap, syntax_error_message
from bc_ast import *
from bc_grammar import JOIN_ERROR, program
from parsy import ParseError, line_info_at
from bc_labels import strip_asm_comment
from bc_stdlib import RuntimeSourceError, parse_module

sys.setrecursionlimit(2000)

codeSegment = 0x1000
heapSegment = 0x3000
codeLimit = None
linkNames = []  # #link names of the current compile, first-seen order (written by --obj, #121)
addrDirectives = []  # address directives of the current compile: (kind, address), source order, repeats kept
lastContext = None  # the Context of the last compile() (--ir reads its recorded ops, #131)
irDirectives = []  # the same #link / #addr directives as IR ops (bc_ir), in source order (--ir, #131)
mainFunctions = set()  # functions whose body is in the main source file or a part (C31), not a header (--obj, D3a)
linkDir = '.'  # folder of the main source of the current compile: first place a #link NAME.basm module is looked up
# the library folder (src/bdos): second place a #link NAME.basm module is looked up (flat mode, C14)
LIBRARY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bdos')

ASMC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bc81asmc', 'bc81asmc.py')

def read_input_file(fname):
    with open(fname, 'r', encoding='utf8') as file_handle:
        return file_handle.read()

def compile(ast, verbose, obj=False, asm_extensions=False, *, source_map=None, source_comments=False):
    """The .basm text of the AST. With the SourceMap of its preprocessed text, errors and warnings are located."""
    bc_log.set_verbose(verbose)
    context = Context(codeSegment, heapSegment, False, codeLimit, obj, asm_extensions,
                      source_map=source_map, source_comments=source_comments)
    context.addr_directives = list(addrDirectives)
    if not obj:
        context.module_labels, context.module_fragments = load_modules(linkNames)
    if obj:
        context.main_functions = set(mainFunctions)
        context.link_names = list(linkNames)
        context.ir_directives = list(irDirectives)
    global lastContext
    lastContext = context
    
    bc_log.trace("{}".format(ast))
    try:
        ast.emit(context)

        if obj:
            output = context.object_basm()
        else:
            context.add_preamble()
            context.add_data_segment()
            context.add_stdlib()
            output = context.basm
    except Exception as ex:
        if len(context.errors) > 0:
            # a consequence of an error that was already reported when it was recorded
            pass
        elif isinstance(ex, CompilerError):
            bc_log.error('internal error: {}'.format(ex))
        else:
            raise
        if bc_log.is_verbose():
            traceback.print_exc()
        sys.exit(1)
    
    if len(context.errors) > 0:
        # every error was already reported by Context.add_error
        sys.exit(1)
    bc_log.trace('No errors')
    
    return output

def find_module(name):
    """The path of NAME.basm for `#link NAME` (flat mode, C14): the main source's folder first, then the
    library folder. None when there is none."""
    for folder in (linkDir, LIBRARY_DIR):
        path = os.path.join(folder, name + '.basm')
        if os.path.isfile(path):
            return path
    return None

def module_error(message):
    bc_log.error(message)
    sys.exit(1)

def read_header_defines(path, module, defines, chain):
    """Collects the #define lines of a header #included by a module (nested #includes too, from the
    header's folder); every other line of a header (prototypes, comments) is skipped."""
    real = os.path.realpath(path)
    if real in chain:
        module_error('{0}: #include cycle through {1}'.format(module, path))
    try:
        content = read_input_file(path)
    except OSError:
        module_error('{0}: cannot read #include {1}'.format(module, path))
    for line in content.splitlines():
        collect_module_directive(line.strip(), os.path.dirname(path), module, defines, chain + [real])

def collect_module_directive(line, folder, module, defines, chain):
    """Handles one `#include`/`#define` line of a module or of a header it includes. True when it was one."""
    if re.match(r'#define(\s|$)', line):
        parsed = parse_define(line)
        if parsed is None:
            module_error('{0}: malformed #define (expected: #define NAME value): {1}'.format(module, line))
        defines[parsed[0]] = parsed[1]
        return True
    if re.match(r'#include(\s|$)', line):
        fname = line[len('#include'):].strip()
        if not fname:
            module_error('{0}: malformed #include (expected: #include NAME): {1}'.format(module, line))
        read_header_defines(os.path.join(folder, fname), module, defines, chain)
        return True
    return False

def substitute_module_code(code, defines):
    """#define substitution in the code part of one module line: whole identifiers (#19, A13), never
    in quoted literals, `:label` references or `label:` definitions."""
    out = []
    pos = 0
    for literal in re.finditer(r"'[^']*'|\"[^\"]*\"", code):
        out.append(substitute_module_tokens(code[pos:literal.start()], defines))
        out.append(literal.group(0))
        pos = literal.end()
    out.append(substitute_module_tokens(code[pos:], defines))
    return ''.join(out)

def substitute_module_tokens(text, defines):
    out = []
    pos = 0
    for match in TOKEN.finditer(text):
        token = match.group(0)
        start, end = match.start(), match.end()
        if token[0].isdigit() or token not in defines:
            continue
        if (start > 0 and text[start - 1] == ':') or text.startswith(':', end):
            continue
        out.append(text[pos:start])
        out.append(defines[token])
        pos = end
    out.append(text[pos:])
    return ''.join(out)

def load_module(path):
    """(exports, [Fragment]) of one library module: its #include/#define lines are dropped and their
    names substituted in the rest of the text, then the text is split into sections (parse_module)."""
    try:
        source = read_input_file(path)
    except OSError as ex:
        module_error('{0}: cannot read module: {1}'.format(path, ex))
    defines = {}
    kept = []
    for line in source.splitlines():
        if not collect_module_directive(line.strip(), os.path.dirname(path), path, defines, [os.path.realpath(path)]):
            kept.append(line)
    lines = []
    for line in kept:
        stripped = line.strip()
        if defines and not stripped.startswith(('.sect', '.global', '.extern')):
            code = strip_asm_comment(line)
            line = substitute_module_code(code, defines) + line[len(code):]
        lines.append(line)
    try:
        return parse_module('\n'.join(lines) + '\n', path)
    except RuntimeSourceError as ex:
        module_error('malformed module: {0}'.format(ex))

def load_modules(names):
    """Flat mode (C14): loads the NAME.basm module of every #link NAME that has one. Returns
    ({exported label: module path}, [(module path, Fragment)] in link order then file order). A #link
    without a module has no effect. Two modules exporting one label is an error."""
    labels = {}
    fragments = []
    for name in names:
        path = find_module(name)
        if path is None:
            bc_log.trace('Link {0}: no {0}.basm module, no effect in flat mode'.format(name))
            continue
        bc_log.trace('Link {0}: module {1}'.format(name, path))
        exports, module_fragments = load_module(path)
        for label in exports:
            if label in labels:
                module_error('{0} is exported by two modules: {1} and {2}'.format(label, labels[label], path))
            labels[label] = path
        fragments += [(path, fragment) for fragment in module_fragments]
    return labels, fragments

def save_output_file(fname, code):
    with open(fname, 'w', encoding='utf8') as file_handle:
        return file_handle.write(code)

IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
# a token starting with a digit is a number, scanned whole, never an identifier
TOKEN = re.compile(r'[A-Za-z_][A-Za-z0-9_]*|[0-9][A-Za-z0-9_]*')
ENDS_WITH_ASM = re.compile(r'(?:^|[^A-Za-z0-9_])asm$')
FUNCTION_HEAD = re.compile(r'(?:byte|word)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(')
LITERAL = re.compile(r"'.'|\"[^\"]*\"")

def find_main_functions(lines, origins):
    """Names of the functions whose body ('{' after the head, at the top level) is on a line of the
    main source file. `origins[i]` is True when preprocessed line i comes from the main file or one of its
    parts (C31)."""
    found = set()
    depth = 0
    last = None  # (name, from the main file) of the last function head at the top level
    for line, main in zip(lines, origins):
        code = LITERAL.sub('', line).split('//', 1)[0]
        if depth == 0:
            match = FUNCTION_HEAD.match(code)
            if match is not None:
                last = (match.group(1), main)
        for c in code:
            if c == '{':
                if depth == 0 and last is not None and last[1]:
                    found.add(last[0])
                depth += 1
            elif c == '}':
                depth = max(depth - 1, 0)
    return found

def parse_define(line):
    """'#define NAME value...' -> (name, value); None if the directive is malformed."""
    parts = line[len('#define'):].strip().split(None, 1)
    if len(parts) < 2 or IDENTIFIER.fullmatch(parts[0]) is None:
        return None
    return parts[0], parts[1].strip()

def substitute_tokens(text, defines, replacements=None, offset=0):
    """Replaces whole identifier tokens (numbers are skipped whole); a value is not rescanned."""
    out = []
    pos = 0
    for match in TOKEN.finditer(text):
        token = match.group(0)
        if token[0].isdigit() or token not in defines:
            continue
        value = defines[token]
        if replacements is not None:
            replacements.append((offset + match.start(), len(token), len(value)))
        out.append(text[pos:match.start()])
        out.append(value)
        pos = match.end()
    out.append(text[pos:])
    return ''.join(out)

def apply_defines(line, defines, asm_extensions=False, *, replacements=None):
    """Applies #define substitution to one source line.

    Code gets whole-token replacement. String literals are left alone, except the one directly
    after the `asm` keyword. Char literals and `//` comments are left alone."""
    def substitute(start, end):
        return substitute_tokens(line[start:end], defines, replacements, start)

    out = []
    code_start = 0
    pos = 0
    length = len(line)
    while pos < length:
        c = line[pos]
        if c == "'" and pos + 2 < length and line[pos + 2] == "'":
            out.append(substitute(code_start, pos))
            out.append(line[pos:pos + 3])  # char literal: may hold a quote or a slash
            pos = code_start = pos + 3
        elif c == '/' and line.startswith('//', pos):
            out.append(substitute(code_start, pos))
            out.append(line[pos:])
            return ''.join(out)
        elif c == '"':
            out.append(substitute(code_start, pos))
            end = line.find('"', pos + 1)
            end = length if end < 0 else end + 1
            literal = line[pos:end]
            if asm_extensions and ENDS_WITH_ASM.search(''.join(out).rstrip()):
                literal = substitute(pos, end)
            out.append(literal)
            pos = code_start = end
        else:
            pos += 1
    out.append(substitute(code_start, length))
    return ''.join(out)

ADDR_SET_TRACE = {'codelimit': 'Code limit', 'code': 'Code segment', 'heap': 'Heap segment',
                  'stack': 'Stack address', 'overlay': 'Overlay address'}

def source_error(message, location):
    bc_log.error(message, location=location)
    sys.exit(1)

def read_directive(newline, defines, defaultdir, obj, location=None):
    """The preprocessing directive on one stripped source line, with the checks shared by preprocess() and
    token mode (tokenize, --tok): None for a code line, else one of
        ('define',)                   the define is already in `defines` (redefinition warns, last wins)
        ('link', NAME)                a valid #link NAME
        ('include', FILE, LINK, PART) read FILE from `defaultdir`; LINK is NAME for an object-mode #include NAME.b
                                      of a library (C13); PART is True for an object-mode #include NAME.b with no
                                      NAME.h: NAME.b is pasted as a part of the including module (C31)
        ('addr', KIND, VALUE)         address directive, KIND in bc_tok.ADDR_KINDS
        ('comment',)                  a line starting with //
    Reports directive errors at the # and exits 1."""
    if(newline.startswith('#define')):
        parsed = parse_define(newline)
        if parsed is None:
            source_error('malformed #define (expected: #define NAME value): {}'.format(newline), location)
        name, value = parsed
        if name in defines and defines[name] != value:
            bc_log.warning("'{0}' redefined: '{1}' replaces '{2}'".format(name, value, defines[name]), location=location)
        defines[name] = value
        return ('define',)

    if(re.match(r'#link(\s|$)', newline)):
        parts = newline[len('#link'):].split()
        if len(parts) != 1 or IDENTIFIER.fullmatch(parts[0]) is None:
            source_error('malformed #link (expected: #link NAME): {}'.format(newline), location)
        return ('link', parts[0])

    if(newline.startswith('#include')):
        fname = newline[9:].strip()
        link = None
        part = False
        if obj and fname.endswith('.b'):
            # object mode (C13): a library is linked, not pasted: read NAME.h and link NAME.o.
            # C31: with no NAME.h, NAME.b is a part of this module and is pasted (no link).
            stem = fname[:-2]
            header = stem + '.h'
            if os.path.isfile(os.path.join(defaultdir, header)):
                if IDENTIFIER.fullmatch(stem) is not None:
                    link = stem
                fname = header
            elif os.path.isfile(os.path.join(defaultdir, fname)):
                part = True
            else:
                source_error('object mode: #include {0}: neither {1} nor {0} found'.format(fname, header), location)
        return ('include', fname, link, part)

    if newline.startswith('#'):
        parts = newline.split()
        kind = parts[0][1:]
        if kind in bc_tok.ADDR_KINDS:
            try:
                value = int(newline[len(kind) + 1:], 16)
                if value < 0:
                    raise ValueError
            except ValueError:
                source_error('malformed address: {}'.format(newline), location)
            if value > 0xffff:
                source_error('address above 0xffff: {}'.format(newline), location)
            return ('addr', kind, value)

    if(newline.startswith('//')):
        return ('comment',)

    return None

def source_lines(content, filename, defaultdir, obj, defines):
    """Walk includes in source order. Paths are relative to the main folder even in nested files."""
    stack = [(filename, True, enumerate(content.splitlines(), 1))]
    chain = [os.path.realpath(filename)] if filename is not None else [None]
    while stack:
        path, main, lines = stack[-1]
        for number, line in lines:
            location = Location.first(path, number, line) if filename is not None else None
            newline = line.strip()
            directive = read_directive(newline, defines, defaultdir, obj, location)
            yield newline, directive, location, main
            if directive is None or directive[0] != 'include':
                continue
            _, fname, _, part = directive
            child = os.path.join(defaultdir, fname)
            try:
                real = os.path.realpath(child)
                if real in chain:
                    source_error('#include cycle through {}'.format(fname), location)
                content = read_input_file(child)
            except FileNotFoundError:
                source_error('#include {} not found'.format(fname), location)
            except (OSError, ValueError) as ex:
                source_error('cannot read #include {0}: {1}'.format(fname, ex), location)
            stack.append((child, part, enumerate(content.splitlines(), 1)))
            chain.append(real)
            break
        else:
            stack.pop()
            chain.pop()

def preprocess(input, verbose, defaultdir, obj=False, asm_extensions=False):
    text, _ = preprocess_with_map(input, verbose, defaultdir, obj, asm_extensions, filename=None)
    return text

def preprocess_with_map(input, verbose, defaultdir, obj=False, asm_extensions=False, *, filename):
    """Return (preprocessed text, SourceMap). The legacy string API has no filename or map."""
    bc_log.set_verbose(verbose)
    bc_log.trace('Preprocessing file')

    global codeLimit, codeSegment, heapSegment
    codeLimit = None  # #codelimit is per compile, unlike #code/#heap
    linkNames.clear()  # so is the #link list
    global linkDir
    linkDir = defaultdir if defaultdir else '.'
    addrDirectives.clear()
    irDirectives.clear()

    source_map = SourceMap(filename) if filename is not None else None
    newlines = []
    neworigins = []
    defines = {}
    for newline, directive, location, main in source_lines(input, filename, defaultdir, obj, defines):
        if directive is None:
            replacements = [] if source_map is not None else None
            newline = apply_defines(newline, defines, asm_extensions, replacements=replacements)
            if newline:
                newlines.append(newline)
                neworigins.append(main)
                if source_map is not None:
                    source_map.add(newline, location, replacements)
        elif directive[0] == 'link':
            if directive[1] not in linkNames:
                linkNames.append(directive[1])
                irDirectives.append(('LINK', (directive[1],)))
            bc_log.trace('Link {}'.format(directive[1]))
        elif directive[0] == 'include':
            fname, link, part = directive[1], directive[2], directive[3]
            if link is not None:
                if link not in linkNames:
                    linkNames.append(link)
                    irDirectives.append(('LINK', (link,)))
                bc_log.trace('Link {} (from #include {}.b)'.format(link, link))
            bc_log.trace('Including {0} {1}'.format('part' if part else 'file', fname))
        elif directive[0] == 'addr':
            kind, value = directive[1], directive[2]
            if kind == 'codelimit':
                codeLimit = value
            elif kind == 'code':
                codeSegment = value
            elif kind == 'heap':
                heapSegment = value
            addrDirectives.append((kind, value))
            irDirectives.append(('ADDR', (bc_tok.ADDR_KINDS[kind], value)))
            bc_log.trace('{0} was set to 0x{1:04x}'.format(ADDR_SET_TRACE[kind], value))

    mainFunctions.clear()
    mainFunctions.update(find_main_functions(newlines, neworigins))
    return '\n'.join(newlines), source_map

def tokenize(infile, verbose=False, asm_extensions=False):
    """Token mode (--tok, #130): the `.TOK` bytes of `infile` and the files it #includes. The same
    directive rules as preprocess() in object mode (read_directive, apply_defines); every line keeps its
    file and its texted line number (10 x host line, blank lines counted). A #link and the link of an
    #include NAME.b become one LINK token each (first-seen order), each address directive an ADDR token.
    A part (#include NAME.b with no NAME.h, C31) gives no LINK; its lines follow under its own FILE marker.
    Any error is reported and exits 1."""
    bc_log.set_verbose(verbose)
    defaultdir = os.path.dirname(infile)
    defines = {}
    links = []
    items = []

    def join_or_add(location, token):
        # #260: a joined literal keeps its first piece's location. LINK/ADDR end a join.
        last = items[-1][1] if items else None
        if last is not None and (token[0] == 'STR') != (last[0] == 'STR') and {token[0], last[0]} & {'ID', 'NUM'}:
            source_error(JOIN_ERROR, location)
        if last is not None and token[0] == 'STR' and last[0] == 'STR':
            joined = last[1] + token[1]
            if len(joined) > bc_tok.MAX_LITERAL:
                source_error('string longer than {0} bytes'.format(bc_tok.MAX_LITERAL), location)
            items[-1] = (items[-1][0], ('STR', joined))
        else:
            items.append((location, token))

    try:
        content = read_input_file(infile)
    except (OSError, UnicodeDecodeError) as ex:
        source_error('cannot read {0}: {1}'.format(infile, ex), None)

    for newline, directive, location, _ in source_lines(content, infile, defaultdir, True, defines):
        if directive is None:
            try:
                tokens = bc_tok.lex(apply_defines(newline, defines, asm_extensions))
            except bc_tok.TokError as ex:
                source_error(str(ex), location)
            for token in tokens:
                join_or_add(location, token)
            continue
        if directive[0] == 'link' or (directive[0] == 'include' and directive[2] is not None):
            link = directive[1] if directive[0] == 'link' else directive[2]
            if link not in links:
                links.append(link)
                items.append((location, ('LINK', link)))
            bc_log.trace('Link {}'.format(link))
        if directive[0] == 'include':
            bc_log.trace('Including file {}'.format(directive[1]))
        elif directive[0] == 'addr':
            items.append((location, ('ADDR', (bc_tok.ADDR_KINDS[directive[1]], directive[2]))))

    # encode consumes one item at a time. Keep its full origin until that item has been written.
    current = None

    def stream():
        nonlocal current
        for current, token in items:
            yield os.path.basename(current.file).upper(), current.line * 10, token

    try:
        return bc_tok.encode(stream())
    except bc_tok.TokError as ex:
        source_error(str(ex), current)

def report_parse_error(input, ex, verbose, source_map):
    message = JOIN_ERROR if ex.expected == {JOIN_ERROR} else syntax_error_message(ex)
    bc_log.error(message, location=source_map.lookup(ex.index))
    if verbose:
        line, _ = line_info_at(input, ex.index)  # 0-based, in the preprocessed source
        lines = input.splitlines()
        first = max(line - 2, 0)
        for i, errLine in enumerate(lines[first:line + 20], first):
            bc_log.stderr('ERR {0}: {1}'.format(i, errLine))
        bc_log.stderr(str(ex))
        traceback.print_exc()

def main():
    parser = argparse.ArgumentParser(description='bc - b language compiler for the bc8186 cpu v 1.8 (261229) (B 1.5)')
    parser.add_argument('infile', type=str,
        help='input file name')
    parser.add_argument('--verbose', action='store_true',
        help='Be more verbose')
    parser.add_argument('--btap', action='store_true',
        help='Save btap file [OBSOLETE]')
    parser.add_argument('--obj', action='store_true',
        help='Write a BOF v1 object FILE.o (through FILE.obj.basm and bc81asmc --obj) for blink.py')
    parser.add_argument('--source-comments', action='store_true',
        help='Add ; file:line comments before functions and statements in the .basm (flat or --obj)')
    parser.add_argument('--asm-extensions', action='store_true',
        help='Host-only extension: accept the text form asm "..." (an error otherwise; not for shared code)')
    parser.add_argument('--tok', action='store_true',
        help='Only lex: write the .TOK token stream FILE.tok (#130), no .basm')
    parser.add_argument('--ir', action='store_true',
        help='Object-mode compile that writes only the .IR stack-machine file FILE.ir (#131), no .basm/.o')
    args = parser.parse_args()
    if args.obj and args.btap:
        parser.error('--obj cannot be combined with --btap')
    if args.tok and (args.obj or args.btap):
        parser.error('--tok cannot be combined with --obj or --btap')
    if args.ir and (args.obj or args.tok or args.btap):
        parser.error('--ir cannot be combined with --obj, --tok or --btap')
    if args.source_comments and (args.tok or args.ir):
        parser.error('--source-comments cannot be combined with --tok or --ir')
    infile = args.infile
    verbose = args.verbose
    bc_log.configure(verbose, infile)
    if args.tok:
        outfile = Path(infile).with_suffix('.tok')
        if outfile.exists():
            outfile.unlink()  # no stale .tok is left behind when this run fails
        data = tokenize(infile, verbose, args.asm_extensions)
        bc_log.trace('Saving token stream {}'.format(outfile))
        with open(outfile, 'wb') as file_handle:
            file_handle.write(data)
        if not verbose:
            bc_log.info('bc: {0} -> {1}'.format(infile, outfile))
        return
    if args.ir:
        irfile = Path(infile).with_suffix('.ir')
        if irfile.exists():
            irfile.unlink()  # no stale .ir is left behind when this run fails
    bc_log.trace('Reading input file {}'.format(infile))
    input = read_input_file(infile)
    input, source_map = preprocess_with_map(input, verbose, os.path.dirname(infile), args.obj or args.ir,
                                            args.asm_extensions, filename=infile)
    if(verbose and not args.ir):
        infilegen = Path(infile).with_suffix(".genb")
        bc_log.trace('Saving generated input file to {0}'.format(infilegen))
        save_output_file(infilegen, input)
    bc_log.trace('Parsing code')
    try:
        ast = program.parse(input)
    except ParseError as ex:
        report_parse_error(input, ex, verbose, source_map)
        sys.exit(1)

    bc_log.trace('Generating code')
    # every build is bc8186 code (#301): flat and object mode; the .IR does not depend on the CPU
    output = compile(ast, verbose, args.obj or args.ir, args.asm_extensions,
                     source_map=source_map, source_comments=args.source_comments)
    source = Path(infile)
    if args.ir:
        try:
            data = bc_ir.encode_context(lastContext)
        except bc_ir.IrError as ex:
            bc_log.error(str(ex))
            sys.exit(1)
        bc_log.trace('Saving IR file {}'.format(irfile))
        with open(irfile, 'wb') as file_handle:
            file_handle.write(data)
        if not verbose:
            bc_log.info('bc: {0} -> {1}'.format(infile, irfile))
        return
    outfile = source.with_name(source.stem + '.obj.basm') if args.obj else source.with_suffix(".basm")
    bc_log.trace('Saving output file {}'.format(outfile))
    header = "; generated by bc from {0} - do not edit\n".format(source.name)
    save_output_file(outfile, header + output)
    if args.obj:
        outfile = assemble_object(outfile, source.with_suffix('.o'))
    bc_log.trace('Done!')
    if not verbose:
        bc_log.info('bc: {0} -> {1}'.format(infile, outfile))

def assemble_object(basm, objfile):
    """Runs `bc81asmc --obj` on the object-mode `.basm` and writes `objfile`. The assembler names the
    module after the file stem, so it assembles a copy named `STEM.basm` in a temp folder: the module is
    the source stem (blink finds `NAME.o` by `#link NAME`), not `STEM.OBJ`. Exits 1 on an assembler error.
    The CPU is always passed as `--cpu` (the bc8186 for every bc.py build, #301)."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, objfile.stem + '.basm')
        shutil.copyfile(basm, copy)
        bc_log.trace('Assembling {0} -> {1}'.format(basm, objfile))
        result = subprocess.run([sys.executable, ASMC, '--obj', '--cpu', bc_ir.TARGET_CPU, copy], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        if result.returncode != 0:
            message = (result.stderr or result.stdout).replace(copy, str(basm)).strip()
            bc_log.error('bc81asmc --obj failed on {0}:\n{1}'.format(basm, message))
            sys.exit(1)
        bc_log.trace(result.stdout.rstrip())
        shutil.copyfile(os.path.join(tmp, objfile.stem + '.o'), objfile)
    return objfile

if __name__ == "__main__":
    main()
