#!/usr/bin/env python3
"""Operator-precedence audit: which B expressions parse differently under two versions of the grammar.

Usage (from the repo root):
    python3 docs/analysis/07-measurements/precedence_audit.py [--base REF] [--files PATH ...]

The BASE grammar is read from a git ref (default origin/master: `git show REF:src/bc/<module>`) into a scratch
directory and imported in isolation from the working-tree grammar (src/bc). Every source is parsed with both;
the expression parser of each grammar records every expression it matches (text span -> tree). The trees are
normalised (EXPRESSION_BINARY chains folded to left-associative binary nodes, EXPRESSION_TERM / parentheses
unwrapped, unary nodes kept) and the outermost spans whose normalised tree differs are printed as
    file:line: old <tree> / new <tree>
followed by one summary line (files scanned, parsed, skipped, differences).

Sources:
  1. every tracked *.b / *.h (git ls-files), `#include` lines removed, preprocessed with src/bc/bc.py preprocess
     (#define values substituted). With --files only the given files are audited, and only source 1 is used.
  2. B programs inside string literals of tracked Python files (ast); %-format / str.format placeholders are
     replaced with the identifier `z` when the literal does not parse as is. Literals that do not parse are
     counted as skipped, not listed.
  3. B examples in tracked markdown (fenced blocks that parse as a program; inline code spans with an operator,
     parsed as `word f() { return SPAN; }`), except docs/specs/plans/ and docs/CHANGELOG.md.
Files / snippets that parse with neither grammar are skipped; a source that parses with the base grammar but
not with the new one is reported as a difference. Stdlib + parsy only; takes a few seconds.
"""
import argparse
import ast
import contextlib
import dataclasses
import io
import os
import re
import subprocess
import sys
import tempfile

MODULES = ('bc_log', 'bc_labels', 'bc_stdlib', 'bc_ast', 'bc_grammar')
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC_BC = os.path.join(REPO, 'src', 'bc')


def load_grammar(directory):
    """Imports the grammar modules found in `directory` under their usual names, then unloads them again."""
    saved = {name: sys.modules.pop(name) for name in MODULES if name in sys.modules}
    sys.path.insert(0, directory)
    try:
        grammar = __import__('bc_grammar')
    finally:
        sys.path.remove(directory)
        for name in MODULES:
            sys.modules.pop(name, None)
        sys.modules.update(saved)
    return grammar


def load_base(ref):
    """The grammar at git ref `ref`; returns (module, commit)."""
    scratch = tempfile.mkdtemp(prefix='precedence_audit_')
    for name in tuple(m + '.py' for m in MODULES) + ('runtime.basm',):  # bc_stdlib reads runtime.basm at import
        blob = subprocess.run(['git', 'show', '%s:src/bc/%s' % (ref, name)], cwd=REPO, capture_output=True)
        if blob.returncode != 0:
            sys.exit('cannot read %s:src/bc/%s: %s' % (ref, name, blob.stderr.decode().strip()))
        with open(os.path.join(scratch, name), 'wb') as handle:
            handle.write(blob.stdout)
    commit = subprocess.run(['git', 'rev-parse', ref], cwd=REPO, capture_output=True, text=True).stdout.strip()
    return load_grammar(scratch), commit


def norm(node):
    """Normalised tree: ('b', op, left, right) / ('u', op, operand) / leaf text."""
    kind = type(node).__name__
    if kind == 'EXPRESSION_BINARY':
        acc = norm(node.operand1)
        for operator, right in node.arguments:
            acc = ('b', operator, acc, norm(right))
        return acc
    if kind == 'EXPRESSION_TERM':
        return norm(node.term)
    if kind == 'EXPRESSION_UNARY':
        return ('u', node.operator, norm(node.operand))
    if dataclasses.is_dataclass(node) and not isinstance(node, type):
        return (kind,) + tuple(norm(getattr(node, f.name)) for f in dataclasses.fields(node))
    if isinstance(node, (list, tuple)):
        return tuple(norm(item) for item in node)
    return node


def fmt(tree):
    if isinstance(tree, tuple) and tree:
        if tree[0] == 'b':
            return '(%s %s %s)' % (fmt(tree[2]), tree[1], fmt(tree[3]))
        if tree[0] == 'u':
            return '%s(%s)' % (tree[1], fmt(tree[2]))
        if tree[0] == 'EXPRESSION_CONSTANT' and len(tree) == 2:
            return str(tree[1])
        if isinstance(tree[0], str) and tree[0].isupper():
            return '%s(%s)' % (tree[0], ', '.join(fmt(x) for x in tree[1:]))
        return '[%s]' % ', '.join(fmt(x) for x in tree)
    return str(tree)


def spans(grammar, text):
    """Parses `text` as a program; returns {(start, end): normalised tree} of every expression matched, or None."""
    expression = grammar.expression
    original = expression.wrapped_fn
    found = {}

    def recording(stream, index):
        result = original(stream, index)
        if result.status:
            found[(index, result.index)] = norm(result.value)
        return result

    expression.wrapped_fn = recording
    try:
        grammar.program.parse(text)
    except Exception:
        return None
    finally:
        expression.wrapped_fn = original
    return found


def compare(old, new, text):
    """Outermost differing spans: list of (start, end, old tree, new tree)."""
    diffs = []
    for (start, end), tree in old.items():
        other = new.get((start, end))
        # a span only one grammar tries (the operand after a unary operator) is no expression at that position
        if other is not None and other != tree:
            diffs.append((start, end, tree, other))
    diffs.sort(key=lambda d: (d[0], -d[1]))
    outer = []
    for diff in diffs:
        if outer and diff[0] >= outer[-1][0] and diff[1] <= outer[-1][1]:
            continue
        outer.append(diff)
    return outer


class Audit:
    def __init__(self, base, new, bc_module):
        self.base, self.new, self.bc = base, new, bc_module
        self.counts = dict(scanned=0, parsed=0, skipped=0, diffs=0)
        self.seen = set()

    def preprocess(self, text, directory):
        text = '\n'.join(l for l in text.splitlines() if not l.strip().startswith('#include'))
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return self.bc.preprocess(text, False, directory)
        except (SystemExit, Exception):  # malformed directives in a snippet: not a program
            return None

    def audit_text(self, label, text, line_of, original=None):
        """Audits one preprocessed program; `line_of(span_text, occurrence)` gives the line to report.
        Returns False when neither grammar parses it."""
        old = spans(self.base, text)
        new = spans(self.new, text)
        if old is None and new is None:
            return False
        self.counts['parsed'] += 1
        if old is None or new is None:
            which = 'new' if new is None else 'old'
            self.report(label, line_of('', 0), 'parses only with the %s grammar' % ('old' if which == 'new' else 'new'), '')
            return True
        occurrences = {}
        for start, end, old_tree, new_tree in compare(old, new, text):
            snippet = ' '.join(text[start:end].split())
            n = occurrences.get(snippet, 0)
            occurrences[snippet] = n + 1
            self.report(label, line_of(snippet, n), 'old ' + fmt(old_tree), 'new ' + fmt(new_tree))
        return True

    def report(self, label, line, old, new):
        key = (label, line, old, new)
        if key in self.seen:
            return
        self.seen.add(key)
        self.counts['diffs'] += 1
        print('%s:%s: %s / %s' % (label, line, old, new))

    def audit_b_file(self, path):
        self.counts['scanned'] += 1
        with open(os.path.join(REPO, path) if not os.path.isabs(path) else path, encoding='latin-1') as handle:
            original = handle.read()
        directory = os.path.dirname(os.path.abspath(os.path.join(REPO, path)))
        text = self.preprocess(original, directory)
        if text is None or not self.audit_text(path, text + '\n', self.line_finder(original)):
            self.counts['skipped'] += 1
            print('%s: skipped (parses with neither grammar)' % path)

    @staticmethod
    def line_finder(original):
        """Maps the text of an expression to the line of its n-th occurrence in the original source."""
        lines = [' '.join(l.split()) for l in original.splitlines()]

        def find(snippet, n):
            hits = [i + 1 for i, l in enumerate(lines) if snippet and snippet in l]
            if not hits:
                return '?'
            return hits[min(n, len(hits) - 1)]
        return find

    def audit_snippet(self, label, text, line, directory, wrap=None, counted=True):
        """A B program embedded in a Python / markdown file. Returns True when it parsed."""
        pre = self.preprocess(text, directory)
        if pre is None:
            return False
        if wrap:
            pre = wrap % pre
        before = self.counts['parsed']
        ok = self.audit_text(label, pre + '\n', lambda snippet, n: line)
        return ok and self.counts['parsed'] > before


PLACEHOLDER = re.compile(r'%(\([^)]*\))?[-+ #0]*\d*(\.\d+)?[sdixXrfc]|\{[A-Za-z_0-9.]*(![rs])?(:[^{}]*)?\}')


def py_literals(path):
    try:
        with open(os.path.join(REPO, path), encoding='utf8') as handle:
            tree = ast.parse(handle.read())
    except (SyntaxError, UnicodeDecodeError, ValueError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            if len(text) > 8 and (';' in text or '{' in text) and not text.startswith('#!'):
                yield node.lineno, text


FENCE = re.compile(r'^(\s*)(```|~~~)')
SPAN = re.compile(r'(?<!`)`([^`\n]+)`(?!`)')
OPERATOR = re.compile(r'[-+*/%&|<>=!#~]|<<|>>')


def md_sources(path):
    """Yields ('block', first line, text) and ('span', line, text) of a markdown file."""
    with open(os.path.join(REPO, path), encoding='utf8') as handle:
        lines = handle.read().splitlines()
    i = 0
    while i < len(lines):
        fence = FENCE.match(lines[i])
        if fence:
            start, body = i + 1, []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith(fence.group(2)):
                body.append(lines[i])
                i += 1
            yield 'block', start + 1, '\n'.join(body)
        else:
            for match in SPAN.finditer(lines[i]):
                if OPERATOR.search(match.group(1)):
                    yield 'span', i + 1, match.group(1)
        i += 1


def tracked(pattern):
    out = subprocess.run(['git', 'ls-files'], cwd=REPO, capture_output=True, text=True, check=True).stdout.split('\n')
    return [p for p in out if re.search(pattern, p)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--base', default='origin/master', help='git ref with the old grammar (default origin/master)')
    parser.add_argument('--files', nargs='+', help='audit only these B files (no embedded snippets)')
    args = parser.parse_args()
    os.chdir(REPO)

    base, commit = load_base(args.base)
    sys.path.insert(0, SRC_BC)
    new = load_grammar(SRC_BC)
    import bc as bc_module  # the working-tree preprocessor
    print('# base %s (%s) vs working tree' % (args.base, commit[:7]))
    audit = Audit(base, new, bc_module)

    if args.files:
        for path in args.files:
            audit.audit_b_file(path)
    else:
        for path in tracked(r'\.(b|h)$'):
            audit.audit_b_file(path)
        b_files = audit.counts['scanned']
        for path in tracked(r'\.py$'):
            for line, text in py_literals(path):
                audit.counts['scanned'] += 1
                directory = os.path.dirname(os.path.join(REPO, path))
                parsed = audit.audit_snippet(path, text, line, directory)
                if not parsed and PLACEHOLDER.search(text):
                    parsed = audit.audit_snippet(path, PLACEHOLDER.sub('z', text), line, directory)
                if not parsed:
                    audit.counts['skipped'] += 1
        py_scanned = audit.counts['scanned'] - b_files
        for path in tracked(r'\.md$'):
            if path.startswith('docs/specs/plans/') or path == 'docs/CHANGELOG.md':
                continue
            for kind, line, text in md_sources(path):
                audit.counts['scanned'] += 1
                directory = os.path.dirname(os.path.join(REPO, path))
                wrap = None if kind == 'block' else 'word f() { return %s; }'
                if kind == 'span':
                    text = text.strip().rstrip(';')
                    wrap = 'word f() { return %s; }'
                    pre_ok = audit.audit_snippet(path, text, line, directory, wrap='word f() { return %s; }')
                else:
                    pre_ok = audit.audit_snippet(path, text, line, directory)
                if not pre_ok:
                    audit.counts['skipped'] += 1
    c = audit.counts
    print('summary: %d sources scanned, %d parsed, %d skipped, %d differences' % (c['scanned'], c['parsed'], c['skipped'], c['diffs']))


if __name__ == '__main__':
    main()
