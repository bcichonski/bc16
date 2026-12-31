"""Static cross-check of MODULE_USES (#319, T19): every source, disc and program an e2e module visibly
references (in the module and the src/tests helpers it imports) is covered by the module's own declaration,
through the closures `--changed` uses. Silent; static checks only; no e2e run, no build.

Limits: it proves that what a module visibly names is declared (under-declaration). It does not prove that a
declared program is really run, nor does it see names computed at run time (follow-up #323).
"""
import ast
import importlib.util
import os
import re
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

_spec = importlib.util.spec_from_file_location("e2e_areas_under_scan", os.path.join(HERE, "e2e_areas.py"))
areas = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(areas)

# The harness files of rule 2: a change there selects every module, their literals are harness defaults.
INFRA = ("e2e_harness", "e2e_areas", "__init__")
SOURCE_EXTS = (".b", ".h", ".basm", ".sectors", ".bddmanifest")
DATA_DIRS = ("src/bc64/testdata/e2e", "src")
_PATH_LITERAL = re.compile(r"[\w.\\/:-]+")
_PRG_NAME = re.compile(r"\b([A-Za-z0-9_]{1,8})[ \t]*\.PRG\b", re.I)

# False positives: (scanned file, reference) -> reason. One entry per reference in one file (the module or the
# helper it lives in, for every module that imports it); no wildcards; a stale entry fails.
ALLOWED = {
    ("e2e_bcc_corpus_lib", "program:bcc"):
        "`bcc b:<name>` is run by the BCC modules only; BCC2/BCC3 modules reuse the helper's host-side functions",
    ("e2e_bcc_corpus_lib", "program:cat"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "program:cha"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "program:cp"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "program:ls"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "program:rm"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "program:texted"): "name of a corpus source in PROGRAMS (read as a pin by its module)",
    ("e2e_bcc_corpus_lib", "source:bank.h"):
        "HEADERS of the BCC corpus; the BLINK link modules import the helper for read_source of their own sources only",
    ("e2e_bcc_corpus_lib", "source:random.h"):
        "HEADERS of the BCC corpus; the BLINK link modules import the helper for read_source of their own sources only",
    ("e2e_bcc_corpus_lib", "source:stdmem.h"):
        "HEADERS of the BCC corpus; the BLINK link modules import the helper for read_source of their own sources only",
    ("e2e_bcc3_lib", "program:bcc3"):
        "`bcc3 b:<name>` runs only for the programs in via_bcc3; the link modules without it never run BCC3",
    ("e2e_bcc3_link_lib", "program:bcc3"):
        "`bcc3 b:<name>` runs only for the programs in via_bcc3; the link modules without it never run BCC3",
    ("test_e2e_bcc64_blink_link", "program:cha"):
        "the link test's own program; the BLINK modules that import its helpers link other objects",
    ("test_e2e_basm_user_errors", "disc:work.bdd"):
        "the temporary name of a copy of utils.bdd (declared as its manifest pin), not the work disc",
    ("test_e2e_basm_workflow", "disc:work.bdd"):
        "the temporary name of a copy of utils.bdd (declared as its manifest pin), not the work disc",
    ("test_e2e_bdos", "program:texted"): "typed to show it is not found on os.bdd alone; never run",
    ("test_e2e_harness", "program:theodore"): "asserted absent from the os.bdd catalog; never run",
    ("test_e2e_utils_disc", "program:theodore"):
        "typed to show it is not found on os.bdd alone; the importer (bcc_disc) reuses helpers only",
}


_ROOT_NAMES = ("SRC", "h.SRC")  # the harness source root (src/) as the tests spell it
_JOINERS = ("os.path.join", "join", "Path", "pathlib.Path")


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return base + "." + node.attr if base else None
    return None


def _joined(node, aliases):
    """The repo path ("src/...") a literal join below the harness source root builds, else None.

    Understands os.path.join(root, "a", "b"), Path(root, "a") and root / "a" with root = h.SRC / SRC or a
    module-level name assigned from such a join. Any non-constant part makes the whole join unknown (None).
    """
    name = _dotted(node)
    if name in _ROOT_NAMES:
        return "src"
    if name in aliases:
        return aliases[name]
    if isinstance(node, ast.Call) and _dotted(node.func) in _JOINERS and node.args:
        parts = [_joined(node.args[0], aliases)]
        parts += [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None
                  for a in node.args[1:]]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        right = node.right
        parts = [_joined(node.left, aliases),
                 right.value if isinstance(right, ast.Constant) and isinstance(right.value, str) else None]
    else:
        return None
    if any(p is None for p in parts):
        return None
    return "/".join(p.strip("/\\") for p in parts)


def _constants(text):
    """The string and bytes constants of a Python source (decoded), docstrings and comments excluded.

    A literal join below the harness source root is reconstructed to its full src/ path and yielded once; its
    parts are not scanned as bare names (a same-named source elsewhere must not stand in for it).
    """
    tree = ast.parse(text)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                    and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    aliases = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and _dotted(node.targets[0]):
            path = _joined(node.value, aliases)
            if path:
                aliases[_dotted(node.targets[0])] = path
    consumed, joins = set(), []
    for node in ast.walk(tree):
        if id(node) in consumed or not isinstance(node, (ast.Call, ast.BinOp)):
            continue
        path = _joined(node, aliases)
        if path:
            joins.append(path)
            consumed.update(id(n) for n in ast.walk(node))
    yield from joins
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and id(node) not in docstrings and id(node) not in consumed:
            if isinstance(node.value, str):
                yield node.value
            elif isinstance(node.value, bytes):
                yield node.value.decode("latin-1")


def _manifest_entries(root):
    """{disc: [(DISC NAME, source path in the manifest)]} of the discs whose manifest exists under root."""
    result = {}
    for disc, manifest in areas.DISC_MANIFESTS.items():
        full = os.path.join(root, manifest)
        if not os.path.isfile(full):
            continue
        entries = []
        with open(full, encoding="utf-8") as handle:
            for line in handle:
                fields = line.split()
                if len(fields) >= 2 and not fields[0].startswith("#") and fields[1] != "-":
                    entries.append((fields[0], fields[1]))
        result[disc] = entries
    return result


class _Catalog:
    """What the manifests under a root know: the programs (disc name, source stem) and which disc carries which."""

    def __init__(self, root):
        self.root = root
        self.carried = {}   # disc -> set of source stems of its .PRG files
        self.names = {}     # lowercase disc name (no extension) and source stem -> source stem
        for disc, entries in _manifest_entries(root).items():
            stems = set()
            for name, source in entries:
                if not name.upper().endswith(".PRG"):
                    continue
                stem = os.path.splitext(os.path.basename(source))[0]
                stems.add(stem)
                self.names[name[:-4].lower()] = stem
                self.names[stem] = stem
            self.carried[disc] = stems


def references(module, root, tests_dir, catalog):
    """[(file stem, kind, ref, targets)] visible in the module and its helpers.

    kind "source": ref is the literal path, targets the existing repo files it can mean;
    kind "disc": ref and targets[0] the disc name; kind "program": ref the source stem.
    """
    found = []
    for stem in [module] + sorted(areas.module_files(module, tests_dir)):
        if stem in INFRA:
            continue
        with open(os.path.join(tests_dir, stem + ".py"), encoding="utf-8") as handle:
            texts = list(_constants(handle.read()))
        for text in texts:
            literal = text.strip()
            if _PATH_LITERAL.fullmatch(literal):
                last = re.split(r"[\\/:]", literal)[-1]
                if last in areas.DISC_MANIFESTS:
                    found.append((stem, "disc", last, [last]))
                elif last.endswith(SOURCE_EXTS):
                    targets = _source_targets(re.sub(r"^[A-Za-z]:", "", literal).replace("\\", "/"), root)
                    if targets:
                        found.append((stem, "source", literal, targets))
            for match in _PRG_NAME.finditer(text):
                program = catalog.names.get(match.group(1).lower())
                if program:
                    found.append((stem, "program", program, []))
            for line in text.splitlines():
                tokens = re.sub(r"^\s*[AaBb]>", "", line).split()
                if tokens and tokens[0].lower() in catalog.names:
                    found.append((stem, "program", catalog.names[tokens[0].lower()], []))
    return found


def _source_targets(path, root):
    """Existing repo files a source literal can mean: its own folders, else the bare-name lookup."""
    if "/" in path:
        options = [prefix + path for prefix in ("", "src/", "src/bc64/")]
    else:
        options = [d + "/" + path for d in areas.SOURCE_DIRS + DATA_DIRS]
    return [o for o in options if os.path.isfile(os.path.join(root, o))]


def _covered(module, kind, ref, targets, catalog, ctx, tests_dir):
    uses = areas.MODULE_USES[module]
    covers = lambda path: areas.module_covers(module, path, ctx, tests_dir)
    if uses["every"]:
        return True
    if kind == "source":
        return any(covers(t) for t in targets)
    if kind == "disc":
        return (ref in uses["discs"] or covers(areas.DISC_MANIFESTS[ref]) or (ref == "os.bdd" and uses["boots"])
                or bool(catalog.carried.get(ref, set()) & set(uses["programs"])))
    source = areas.program_source(ref, ctx.root)
    if ref in uses["programs"] or (source and covers(source)):
        return True
    return any(ref in stems and (disc in uses["discs"] or covers(areas.DISC_MANIFESTS[disc]))
               for disc, stems in catalog.carried.items())


def uncovered(module, root, tests_dir, ctx, catalog):
    """Sorted (file, kind, ref) of the visible references the declaration of the module does not cover."""
    return sorted({(f, k, r) for f, k, r, t in references(module, root, tests_dir, catalog)
                   if not _covered(module, k, r, t, catalog, ctx, tests_dir)})


def check(modules, root, tests_dir, allowed):
    """Failure lines of the whole check: uncovered references (not allowed) and stale allow entries."""
    ctx = areas.selection_context(root)
    catalog = _Catalog(root)
    problems, used = [], set()
    for module in modules:
        for file, kind, ref in uncovered(module, root, tests_dir, ctx, catalog):
            key = (file, kind + ":" + ref)
            if key in allowed:
                used.add(key)
                continue
            hint = {"source": "programs/builds/pins of the path, or a disc that builds it",
                    "disc": "discs, a manifest pin, or a program on it",
                    "program": "programs, or the disc that carries it in discs"}[kind]
            problems.append("%s: %s reference %r (in %s) is not declared; declare it in %s" %
                            (module, kind, ref, file, hint))
    problems.extend("stale allow-list entry %r: the reference is no longer extracted or is now covered" % (key,)
                    for key in sorted(set(allowed) - used))
    return problems


class RealTreeTests(unittest.TestCase):
    def test_every_visible_reference_of_every_e2e_module_is_declared(self):
        modules = areas.discover_modules(HERE)
        for file, ref in ALLOWED:
            self.assertTrue(os.path.isfile(os.path.join(HERE, file + ".py")), file)
            self.assertRegex(ref, r"^(source|disc|program):\S")
        for reason in ALLOWED.values():
            self.assertTrue(reason.strip())
        problems = check(modules, REPO, HERE, ALLOWED)
        self.assertEqual([], problems, "\n" + "\n".join(problems))

    def test_a_module_copying_utils_bdd_as_a_temporary_work_bdd_pins_utils_not_work(self):
        for module in ("test_e2e_basm_workflow", "test_e2e_basm_user_errors"):
            pins = areas.MODULE_USES[module]["pins"]
            self.assertIn(areas.DISC_MANIFESTS["utils.bdd"], pins, module)
            self.assertNotIn(areas.DISC_MANIFESTS["work.bdd"], pins, module)


class ScannerTests(unittest.TestCase):
    """The scanner on small fixture trees (a root with src/ and a tests folder)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.tests = os.path.join(self.root, "src", "tests")
        os.makedirs(self.tests)
        for rel, text in {
            "src/bdos/hello.b": "main() {}\n",
            "src/bdos/other.b": "main() {}\n",
            "src/bdos/ls.b": "main() {}\n",
            "src/bdos/helper.b": "f() {}\n",
            "src/bdos/boot.basm": "\n", "src/bdos/bdos.b": "main() {}\n",
            "src/disc.bddmanifest": "BDOS.SYS bdos/bdos.prg SR\nLS.PRG bdos/ls.prg SRX\nHELLOWRD.PRG bdos/hello.prg RX\n",
            "src/bcc.bddmanifest": "BDOS.SYS bdos/bdos.prg SR\nHELLOWRD.PRG bdos/hello.prg RX\n",
            "src/utils.bddmanifest": "BDOS.SYS bdos/bdos.prg SR\n",
        }.items():
            self._write(rel, text)

    def _write(self, rel, text):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    def _module(self, body, name="test_e2e_x"):
        self._write("src/tests/%s.py" % name, body)

    def _check(self, uses, allowed=None, module="test_e2e_x"):
        declared = {module: areas._uses(**uses)}
        with mock.patch.dict(areas.MODULE_USES, declared, clear=True):
            return check([module], self.root, self.tests, allowed or {})

    def test_an_undeclared_source_literal_is_reported(self):
        self._module('X = "hello.b"\n')
        problems = self._check({"programs": ("ls",), "boots": False})
        self.assertEqual(1, len(problems))
        self.assertIn("hello.b", problems[0])

    def test_a_source_covered_by_program_builds_pins_or_every_is_not_reported(self):
        self._module('X = "hello.b"\nY = "src/bdos/other.b"\n')
        for uses in ({"programs": ("hello",), "pins": ("src/bdos/other.b",)},
                     {"builds": ("src/bdos/hello.b", "src/bdos/other.b")},
                     {"pins": ("src/bdos/*.b",)}, {"every": True}):
            self.assertEqual([], self._check(dict(uses, boots=False)), uses)

    def test_a_program_source_closure_covers_its_includes(self):
        self._write("src/bdos/hello.b", '#include "helper.b"\n')
        self._module('X = "helper.b"\n')
        self.assertEqual([], self._check({"programs": ("hello",), "boots": False}))

    def test_a_scratch_name_and_a_docstring_and_a_comment_are_ignored(self):
        self._module('"""Reads src/bdos/hello.b and bcc.bdd."""\n# other.b\nX = "abc.b"\n'
                     'def f():\n    """other.b"""\n')
        self.assertEqual([], self._check({"boots": False}))

    def test_a_disc_is_covered_by_inspection_manifest_pin_boot_or_a_program_on_it(self):
        self._module('X = "bcc.bdd"\n')
        self.assertEqual(1, len(self._check({"boots": False})))
        for uses in ({"discs": ("bcc.bdd",)}, {"pins": ("src/bcc.bddmanifest",)},
                     {"programs": ("hello",)}, {"every": True}):
            self.assertEqual([], self._check(dict(uses, boots=False)), uses)
        self._module('X = "os.bdd"\n')
        self.assertEqual(1, len(self._check({"boots": False})))
        self.assertEqual([], self._check({"boots": True}))

    def test_a_prg_name_and_a_tool_word_map_to_their_source_stem(self):
        self._module('X = b"HELLOWRD.PRG"\nY = "A>ls\\n"\n')
        problems = self._check({"boots": False})
        self.assertEqual(2, len(problems))
        self.assertTrue(any("'hello'" in p for p in problems))
        self.assertTrue(any("'ls'" in p for p in problems))
        self.assertEqual([], self._check({"programs": ("hello", "ls"), "boots": False}))

    def test_a_program_listed_on_an_inspected_disc_is_covered(self):
        self._module('X = b"LS      .PRG"\n')
        self.assertEqual(1, len(self._check({"boots": False})))
        self.assertEqual([], self._check({"discs": ("os.bdd",), "boots": False}))

    def test_a_reference_in_a_helper_imported_in_parentheses_counts_for_the_importer(self):
        self._write("src/tests/e2e_helper_lib.py", 'NAME = "hello.b"\n')
        self._module("from tests import (\n    e2e_helper_lib,\n)\n")
        problems = self._check({"boots": False})
        self.assertEqual(1, len(problems))
        self.assertIn("e2e_helper_lib", problems[0])

    def test_the_harness_files_are_not_scanned(self):
        self._write("src/tests/e2e_harness.py", 'NAME = "hello.b"\n')
        self._module("import e2e_harness\n")
        self.assertEqual([], self._check({"boots": False}))

    def test_an_allowed_reference_passes_and_a_stale_entry_fails(self):
        self._module('X = "hello.b"\n')
        allowed = {("test_e2e_x", "source:hello.b"): "typed onto a disc"}
        self.assertEqual([], self._check({"boots": False}, allowed))
        self.assertEqual(1, len(self._check({"programs": ("hello",), "boots": False}, allowed)))  # now covered
        gone = {("test_e2e_x", "source:other.b"): "no longer referenced"}
        self.assertEqual(2, len(self._check({"boots": False}, gone)))

    def test_the_owner_evidence_a_smoke_reading_helloworld_declaring_only_bcc(self):
        self._write("src/bdos/helloworld.b", "main() {}\n")
        self._write("src/bcc64/bcc.b", "main() {}\n")
        self._module('SRC = "helloworld.b"\nTOOL = "bcc"\n')
        # BCC alone is declared: the file it reads as input is not
        problems = self._check({"programs": ("bcc",), "boots": False})
        self.assertEqual(1, len(problems))
        self.assertIn("helloworld.b", problems[0])
        self.assertEqual([], self._check({"programs": ("bcc",), "pins": ("src/bdos/helloworld.b",),
                                          "boots": False}))

    def test_the_owner_evidence_a_module_naming_bcc_bdd_without_inspecting_or_running_on_it(self):
        self._write("src/bcc64/bcc.b", "main() {}\n")
        self._module('A = "bcc.bdd"\n')
        problems = self._check({"programs": ("bcc",), "boots": False})
        self.assertEqual(1, len(problems))
        self.assertIn("bcc.bdd", problems[0])

    def test_a_literal_join_below_the_source_root_is_checked_as_its_full_path(self):
        self._write("src/bcc64/hello.b", "main() {}\n")  # same name as src/bdos/hello.b
        self._module('import os\nX = os.path.join(h.SRC, "bcc64", "hello.b")\n')
        # the bdos program of that name is declared, the file the join names is not
        problems = self._check({"builds": ("src/bdos/hello.b",), "boots": False})
        self.assertEqual(1, len(problems))
        self.assertIn("src/bcc64/hello.b", problems[0])
        self.assertEqual([], self._check({"builds": ("src/bcc64/hello.b",), "boots": False}))

    def test_joins_through_a_module_alias_path_and_slash_are_reconstructed(self):
        self._write("src/bcc64/hello.b", "main() {}\n")
        self._module('import os\nD = os.path.join(h.SRC, "bcc64")\nA = os.path.join(D, "hello.b")\n'
                     'B = Path(SRC) / "bcc64" / "hello.b"\n')
        for uses in ({"builds": ("src/bdos/hello.b",)}, {"programs": ("ls",)}):
            problems = self._check(dict(uses, boots=False))
            self.assertEqual(1, len(problems), uses)
            self.assertIn("src/bcc64/hello.b", problems[0])
        self.assertEqual([], self._check({"builds": ("src/bcc64/hello.b",), "boots": False}))

    def test_a_join_with_a_computed_part_is_not_reconstructed(self):
        self._module('import os\nX = os.path.join(h.SRC, "bdos", name)\nY = os.path.join(tmp, "hello.b")\n')
        self.assertEqual(1, len(self._check({"boots": False})))  # only the bare "hello.b" of the tmp join


if __name__ == "__main__":
    unittest.main()
