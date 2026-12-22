"""The assembler pre-pass: `#include`, `#define` and `#link` lines (#114), assembler parts (#252, A17).

The pre-pass reads the main source line by line. A line whose first non-blank text is `#include`, `#define`
or `#link` (followed by a blank or the end of the line) is a directive; it is replaced by a bare `;` comment line in the
text handed to the parser, so a directive line has no address and no bytes. Every other line is passed on unchanged.

`#code`, `#heap` and `#codelimit` lines (`#code ADDR`, the B spelling of the address: `0x6000`, `6000`, `0X6000`) are
recorded the same way and blanked too; `--obj` writes an `ad` record for each (A15). A malformed one is an error.

`#include NAME.basm` in the main source or in a part is an assembler **part** (A17): the lines of NAME.basm are pasted
after the (blanked) include line and assembled exactly as if written there; a part may include headers and other
parts. Every other `#include NAME` reads a B header (blank lines, `//` comments, `#define`, `#include`, `#link` and
one-line prototypes, which are skipped); headers never contribute code or lines to the parser text, and a `.basm`
included from a header is read as a header. Every file is looked up in the directory of the main source at every
nesting level. A missing file and an include cycle are errors at the include line.

The parser text is therefore made of **parser lines**: the main file's lines with every part pasted in. Without a part
the parser lines are the main file's lines (same numbers). With a part, `result.line_map` maps a parser line back to
its file and line; the diagnostics of the parse and of the compile step are translated with it (`locate`).

Define table API (for the resolution of names in operands, T2):

    result = prepass(text, path)
    result.text            the parser text (main file lines with the parts pasted in, directives blanked)
    result.source          the same lines unblanked (the listing source: each pasted line once, in order)
    result.expanded        the source with every part pasted in place of its include line (assembles the same)
    result.line_map        None without a part, else a LineMap (parser line -> file, line)
    result.defines         a DefineTable
    result.link_names      the #link names, first-seen order, no duplicates
    result.link_occurrences every #link in reading order, repeats included: LinkOccurrence(name, parser line)
    result.addr_directives every #code/#heap/#codelimit in reading order: AddrDirective(kind, value, parser line)
    result.diagnostics     errors and warnings, in reading order, already at their own file and line
                           (Diagnostic.file/.text name a header or a part)
    result.errors          True when there is any error (then the run must stop before parsing)

    define = result.defines.lookup('NAME', lineno)

`lookup(name, lineno)` returns the `Define` in effect on parser line `lineno` (the last `#define NAME` taken
in reading order that takes effect at or before that line), or None. A define takes effect from the line after
its directive; every define of a header takes effect from the line after the `#include` line.
A `Define` has `name`, `value` (text, as written, without the trailing comment), `effective_line`, and the
`file`/`line` where it was written. Values are not checked here; the user of a name checks it.

`expand_source(path)` reads a file and returns `result.expanded` (raises AssemblerError on a pre-pass error): the whole
text of a split source, for tools and tests that need it as one text.
"""
import dataclasses
import os
import re
import sys
from collections import namedtuple

from bc81asmc_diag import AssemblerError, Diagnostic

_SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SRC not in sys.path:
    sys.path.append(_SRC)

import bc818x_isa as isa
import bof

IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
PART_SUFFIX = '.basm'
DIRECTIVE = re.compile(r'([ \t]*)#(include|define|link)(?=[ \t]|$)')
ADDR_DIRECTIVE = re.compile(r'([ \t]*)#(code|heap|codelimit)(?=[ \t]|$)')
# the B compiler's spelling of an address: int(text, 16), so 0x6000, 0X6000 and 6000 are the same value
ADDR_VALUE = re.compile(r'(?:0[xX])?[0-9A-Fa-f]+')
ADDR_KINDS = {'code': bof.ADDR_CODE, 'heap': bof.ADDR_HEAP, 'codelimit': bof.ADDR_CODELIMIT}
PROTOTYPE = re.compile(r'(?:byte|word)[ \t]+[A-Za-z_][A-Za-z0-9_]*[ \t]*\([^()]*\)[ \t]*(?:\*\*\*)?[ \t]*;?[ \t]*(?://.*)?')
# the bc8186 names are register names on every --cpu (#215, D-7)
RESERVED = frozenset(isa.REGISTER_NAMES) | frozenset(isa.PAIR_NAMES) \
    | frozenset(isa.BC8186_REGISTERS) | frozenset(isa.BC8186_PAIRS)


# one `#link` line in reading order; `line` is the parser line it belongs to (a header's #link: the #include line)
LinkOccurrence = namedtuple('LinkOccurrence', 'name line')

# one `#code`, `#heap` or `#codelimit` line: `kind` is a bof.ADDR_* value, `value` the address, `line` the parser line
AddrDirective = namedtuple('AddrDirective', 'kind value line')


class Define:
    def __init__(self, name, value, effective_line, file, line):
        self.name = name
        self.value = value
        self.effective_line = effective_line
        self.file = file
        self.line = line

    def __repr__(self):
        return 'Define({0!r}, {1!r}, from line {2})'.format(self.name, self.value, self.effective_line)


class DefineTable:
    """All defines in reading order; `lookup` answers 'the define in effect at parser line L'."""

    def __init__(self):
        self._by_name = {}

    def add(self, define):
        self._by_name.setdefault(define.name, []).append(define)

    def lookup(self, name, lineno):
        for define in reversed(self._by_name.get(name, ())):
            if define.effective_line <= lineno:
                return define
        return None

    def current(self, name):
        """The latest define of `name` in reading order (what the pre-pass has seen so far)."""
        entries = self._by_name.get(name)
        return entries[-1] if entries else None

    def names(self):
        return list(self._by_name)

    def __len__(self):
        return sum(len(v) for v in self._by_name.values())

    def __bool__(self):
        return bool(self._by_name)


class LineMap:
    """Parser line -> (file, line, text) of the line's own file; file None = the main source."""

    def __init__(self, origins):
        self._origins = origins

    def origin(self, lineno):
        """(file, line, text) of parser line `lineno`, or None outside the parser text."""
        if 1 <= lineno <= len(self._origins):
            return self._origins[lineno - 1]
        return None

    def name(self, lineno):
        """`line L` for the main source, `line L of NAME.basm` for a part (in messages that name another line)."""
        origin = self.origin(lineno)
        if origin is None:
            return 'line {0}'.format(lineno)
        if origin[0] is None:
            return 'line {0}'.format(origin[1])
        return 'line {0} of {1}'.format(origin[1], os.path.basename(origin[0]))

    def locate(self, diagnostic):
        """`diagnostic` (at a parser line, no file) moved to its own file and line; others are returned as they are."""
        origin = self.origin(diagnostic.line) if diagnostic.file is None else None
        if origin is None:
            return diagnostic
        file, line, text = origin
        return dataclasses.replace(diagnostic, line=line, file=file, text=text)


def locate(diagnostics, line_map):
    """The diagnostics of the parse or compile step at their own file and line (unchanged without a part)."""
    if line_map is None:
        return list(diagnostics)
    return [line_map.locate(d) for d in diagnostics]


class PrepassResult:
    def __init__(self):
        self.text = ''
        self.source = ''
        self.expanded = ''
        self.line_map = None
        self.defines = DefineTable()
        self.link_names = []
        self.link_occurrences = []
        self.addr_directives = []
        self.diagnostics = []

    @property
    def errors(self):
        return any(d.severity == 'error' for d in self.diagnostics)


def strip_comment(text, marker):
    """`text` without a trailing `marker` comment; a char literal ('x') may hold the marker."""
    pos = 0
    while pos < len(text):
        if text[pos] == "'" and pos + 2 < len(text) and text[pos + 2] == "'":
            pos += 3
            continue
        if text.startswith(marker, pos):
            return text[:pos]
        pos += 1
    return text


class _Prepass:
    def __init__(self, main_text, main_path):
        self.main_text = main_text
        self.main_path = main_path
        self.base_dir = os.path.dirname(main_path)
        self.result = PrepassResult()

    def diag(self, line, column, message, file=None, text=None, severity='error'):
        self.result.diagnostics.append(Diagnostic(line, column, message, severity, file, text))

    def run(self):
        self.out = []         # parser lines
        self.source = []      # the same lines, unblanked
        self.expanded = []    # the source with every part in place of its include line
        self.origins = []     # per parser line: (file, line, text); file None = the main source
        self.parts = False
        self.paste(self.main_text.split('\n'), None, None, [os.path.realpath(self.main_path)])
        self.result.text = '\n'.join(self.out)
        self.result.source = '\n'.join(self.source)
        self.result.expanded = '\n'.join(self.expanded)
        if self.parts:
            self.result.line_map = LineMap(self.origins)
        return self.result

    def paste(self, lines, file, text, chain):
        """The lines of the main source (file None) or of a part, appended to the parser text."""
        for index, line in enumerate(lines):
            line_no = index + 1
            parser_line = len(self.out) + 1
            self.origins.append((file, line_no, text))
            self.source.append(line)
            match = DIRECTIVE.match(line)
            if match is None:
                self.expanded.append(line)
                addr = ADDR_DIRECTIVE.match(line)
                if addr is None:
                    self.out.append(line)
                    continue
                self.out.append(';')
                self.addr_directive(addr, line, line_no, file, text, parser_line)
                continue
            self.out.append(';')
            if not self.is_part(match, line):
                self.expanded.append(line)
            self.directive(match, line, line_no, ';', file, text, parser_line, chain)

    @staticmethod
    def is_part(match, line):
        parts = strip_comment(line[match.end(2):], ';').split()
        return match.group(2) == 'include' and len(parts) == 1 and parts[0].endswith(PART_SUFFIX)

    def addr_directive(self, match, line, line_no, file, text, parser_line):
        """Handles one `#code`, `#heap` or `#codelimit` line of the main source or a part (not a header)."""
        kind = match.group(2)
        column = match.start(2)  # 1-based column of the '#'
        parts = strip_comment(line[match.end(2):], ';').split()
        if len(parts) != 1 or ADDR_VALUE.fullmatch(parts[0]) is None or int(parts[0], 16) > 0xffff:
            self.diag(line_no, column, 'malformed #{0} (expected: #{0} 0xHHHH, an address up to 0xffff)'.format(kind),
                      file=file, text=text)
            return
        self.result.addr_directives.append(AddrDirective(ADDR_KINDS[kind], int(parts[0], 16), parser_line))

    def directive(self, match, line, line_no, marker, file, text, main_line, chain):
        """Handles one directive line of the main source (file None), a part (marker ';') or a header (marker '//')."""
        kind = match.group(2)
        column = match.start(2)  # 1-based column of the '#'
        body = strip_comment(line[match.end(2):], marker)
        where = dict(file=file, text=text)
        if kind == 'define':
            parts = body.strip().split(None, 1)
            if len(parts) < 2 or IDENTIFIER.fullmatch(parts[0]) is None:
                self.diag(line_no, column, 'malformed #define (expected: #define NAME value)', **where)
                return
            name, value = parts[0], parts[1].strip()
            namecol = line.index(name, match.end(2)) + 1
            if name in RESERVED:
                self.diag(line_no, namecol, "'{0}' is a register name and cannot be #defined".format(name), **where)
                return
            old = self.result.defines.current(name)
            if old is not None and old.value != value:
                self.diag(line_no, namecol, "'{0}' redefined: '{1}' replaces '{2}'".format(name, value, old.value),
                          severity='warning', **where)
            self.result.defines.add(Define(name, value, main_line + 1, file or self.main_path, line_no))
        elif kind == 'link':
            parts = body.split()
            if len(parts) != 1 or IDENTIFIER.fullmatch(parts[0]) is None:
                self.diag(line_no, column, 'malformed #link (expected: #link NAME)', **where)
                return
            self.result.link_occurrences.append(LinkOccurrence(parts[0], main_line))
            if parts[0] not in self.result.link_names:
                self.result.link_names.append(parts[0])
        else:
            parts = body.split()
            if len(parts) != 1:
                self.diag(line_no, column, 'malformed #include (expected: #include NAME)', **where)
                return
            namecol = line.index(parts[0], match.end(2)) + 1
            self.include(parts[0], line_no, namecol, file, text, main_line, chain,
                         marker == ';' and parts[0].endswith(PART_SUFFIX))

    def include(self, name, line_no, column, file, text, main_line, chain, part=False):
        path = os.path.join(self.base_dir, name)
        real = os.path.realpath(path)
        where = dict(file=file, text=text)
        if real in chain:
            self.diag(line_no, column, "include cycle: '{0}' includes itself".format(name), **where)
            return
        try:
            with open(path, 'r', encoding='utf8') as handle:
                content = handle.read()
        except (OSError, UnicodeDecodeError) as error:
            reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
            self.diag(line_no, column, "cannot read include file '{0}': {1}".format(name, reason), **where)
            return
        if part:
            self.parts = True
            lines = content.split('\n')
            if lines and lines[-1] == '':
                lines.pop()   # the newline that ends the last line
            self.paste(lines, path, content, chain + [real])
            return
        self.header(path, content, main_line, chain + [real])

    def header(self, path, content, main_line, chain):
        for index, line in enumerate(content.split('\n')):
            if line.endswith('\r'):
                line = line[:-1]
            line_no = index + 1
            stripped = line.strip()
            if not stripped or stripped.startswith('//'):
                continue
            match = DIRECTIVE.match(line)
            if match is not None:
                self.directive(match, line, line_no, '//', path, content, main_line, chain)
            elif PROTOTYPE.fullmatch(stripped) is None:
                self.diag(line_no, len(line) - len(line.lstrip()) + 1,
                          'unexpected line in a header (only #define, #include, #link and prototypes are allowed)',
                          file=path, text=content)


def prepass(text, path):
    """Runs the pre-pass over the main source `text` read from `path`; returns a PrepassResult."""
    return _Prepass(text, path).run()


def expand_source(path):
    """The whole text of the source at `path`: every `#include NAME.basm` part pasted in place of its include line
    (nested parts too). It assembles to the same bytes as the split source.
    Raises AssemblerError on a pre-pass error."""
    with open(path, 'r', encoding='utf8') as handle:
        text = handle.read()
    result = prepass(text, path)
    if result.errors:
        raise AssemblerError(result.diagnostics)
    return result.expanded
