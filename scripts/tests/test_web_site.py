"""Release-suite test of the web console page in the built site (no browser).

The real page (src/web/) and the real emulator sources are copied into a temp source root; the
build outputs are stand-ins written to a temp folder. scripts/make_web.py assembles the site from
them, and the tests then check the site layout: the page files sit in the site root, every local
reference of the page and of its scripts resolves, and external URLs are https and version-pinned.
External script and stylesheet tags carry integrity and crossorigin; the Pyodide URL passed to
import() and loadPyodide() carries the pinned version and has no SRI. Plain <a href> links are not checked.
Only the standard library is used. Nothing is pinned to counts, UI strings or docs text.
Run from scripts/: python3 -m unittest tests.test_web_site -v
"""

import base64
import binascii
import html.parser
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import make_release  # noqa: E402
import make_web  # noqa: E402

ROOT = make_release.find_root(SCRIPTS)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BUILD_DATE = "2026-12-10T12:00:00Z"
MAP_TEXT = "0x0100 label other\n0x0abc label readstr_loop\n0x0def label var_promptbuf\n"
MAP_PATH = "src/bc81asmc/bcOS/bcos.map"
PAGE0_MAP_PATH = "src/build/bdos128/bdos7.map"
PAGE0_MAP_TEXT = "0x0123 label readstr_loop\n"
PAGE = os.path.join(ROOT, "src", "web")
PINNED_PATH_RE = re.compile(r"[a-z-]+@\d+\.\d+\.\d+/")
SRI_TOKEN_RE = re.compile(r"^(sha256|sha384|sha512)-([A-Za-z0-9+/]+={0,2})$")
SRI_DIGEST_BYTES = {"sha256": 32, "sha384": 48, "sha512": 64}
SITE_FILE_REF_RE = re.compile(r'"([^"\s]+\.(?:json|zip))"')
WORKER_REF_RE = re.compile(r'new Worker\(\s*"([^"]+)"')
JS_URL_RE = re.compile(r'"(https?://[^"]*)"')
JS_CONST_RE = re.compile(r"^const\s+(\w+)\s*=\s*([^;]+);", re.MULTILINE)
IMPORT_ARG_RE = re.compile(r"\bimport\(\s*(\w+)\s*\)")
LOAD_INDEX_RE = re.compile(r"\bloadPyodide\(\s*\{\s*indexURL:\s*(\w+)")


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as handle:
        handle.write(data)


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def js_string_constants(text):
    """The top-level `const NAME = "a" + NAME2 + "b";` string constants, resolved in file order.

    A constant that is not a plain join of string literals and earlier constants is left out.
    """
    values = {}
    for name, expr in JS_CONST_RE.findall(text):
        out = ""
        for part in (piece.strip() for piece in expr.split("+")):
            if len(part) >= 2 and part[0] == part[-1] == '"':
                out += part[1:-1]
            elif part in values:
                out += values[part]
            else:
                break
        else:
            values[name] = out
    return values


def is_external(url):
    parts = urllib.parse.urlsplit(url)
    return bool(parts.scheme) or url.startswith("//")


def pinned_path(url):
    """True when the version pin sits in the URL path as `@<version>/` (not in a query or fragment)."""
    return bool(PINNED_PATH_RE.search(urllib.parse.urlsplit(url).path))


def has_valid_sri(value):
    """True when the integrity attribute holds a sha256/384/512 token whose base64 digest has the right length."""
    for token in value.split():
        match = SRI_TOKEN_RE.match(token)
        if not match:
            continue
        try:
            digest = base64.b64decode(match.group(2), validate=True)
        except binascii.Error:
            continue
        if len(digest) == SRI_DIGEST_BYTES[match.group(1)]:
            return True
    return False


def page_files():
    """Paths (relative to src/web, '/' separated) of the page sources, as the page ships them."""
    found = []
    for folder, dirs, files in os.walk(PAGE):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        for name in files:
            if not name.startswith(".") and not name.endswith((".pyc", ".pyo")):
                found.append(os.path.relpath(os.path.join(folder, name), PAGE).replace(os.sep, "/"))
    return sorted(found)


class PageRefs(html.parser.HTMLParser):
    """The script and stylesheet tags of index.html (plain anchors are left out on purpose)."""

    def __init__(self):
        super().__init__()
        self.scripts = []
        self.stylesheets = []

    def handle_starttag(self, tag, attrs):
        attributes = {name: (value if value is not None else "") for name, value in attrs}
        if tag == "script" and "src" in attributes:
            self.scripts.append(attributes)
        if tag == "link" and "stylesheet" in attributes.get("rel", "").lower().split():
            self.stylesheets.append(attributes)


class WebSiteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test_web_site-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.source = self.fake_source()
        self.built = os.path.join(self.tmp, "built")
        self.write_built()
        self.out = os.path.join(self.tmp, "site")
        self.notes = []
        make_web.make_web(self.source, self.out, built_root=self.built, commit=COMMIT,
                          build_date=BUILD_DATE, note=self.notes.append)

    def fake_source(self):
        """A temp source root: the real emulator sources and the real page."""
        root = os.path.join(self.tmp, "source")
        src = os.path.join(ROOT, "src")
        for name in ("bc818x_isa.py", "bc64.py"):
            write(os.path.join(root, "src", name), read_bytes(os.path.join(src, name)))
        for name in os.listdir(os.path.join(src, "bc64")):
            if name.endswith(".py"):
                write(os.path.join(root, "src", "bc64", name),
                      read_bytes(os.path.join(src, "bc64", name)))
        for relative in page_files():
            write(os.path.join(root, "src", "web", *relative.split("/")),
                  read_bytes(os.path.join(PAGE, *relative.split("/"))))
        return root

    def write_built(self):
        """Stand-in build outputs: every required file with its own bytes, and the bcOS map."""
        for path in make_release.BC64_BUILT_FILES:
            write(os.path.join(self.built, *path.split("/")), b"stand-in " + path.encode())
        write(os.path.join(self.built, *MAP_PATH.split("/")), MAP_TEXT)
        write(os.path.join(self.built, *PAGE0_MAP_PATH.split("/")), PAGE0_MAP_TEXT)

    def site_path(self, relative):
        return os.path.join(self.out, *relative.split("/"))

    def index_refs(self):
        parser = PageRefs()
        parser.feed(read_text(self.site_path("index.html")))
        return parser


class PageInSiteTests(WebSiteCase):
    def test_page_files_are_in_the_site_root(self):
        files = page_files()
        self.assertTrue(files, "src/web/ holds no page files")
        for relative in files:
            self.assertTrue(os.path.isfile(self.site_path(relative)), relative)

    def test_build_prints_no_missing_page_note(self):
        self.assertEqual(self.notes, [])

    def test_site_root_holds_the_entry_page_and_worker(self):
        for relative in ("index.html", "app.js", "worker.js", "style.css"):
            self.assertTrue(os.path.isfile(self.site_path(relative)), relative)


class LocalReferenceTests(WebSiteCase):
    def test_local_script_and_stylesheet_tags_resolve(self):
        refs = self.index_refs()
        local = [attrs["src"] for attrs in refs.scripts if not is_external(attrs["src"])]
        local += [attrs["href"] for attrs in refs.stylesheets if not is_external(attrs["href"])]
        self.assertTrue(local, "index.html has no local script or stylesheet to check")
        for url in local:
            path = urllib.parse.urlsplit(url).path
            self.assertTrue(os.path.isfile(self.site_path(path)), url)

    def test_worker_script_resolves(self):
        matches = list(WORKER_REF_RE.finditer(read_text(os.path.join(PAGE, "app.js"))))
        self.assertTrue(matches, "app.js creates no module worker with a literal URL")
        for match in matches:
            url = match.group(1)
            self.assertFalse(is_external(url), url)
            self.assertTrue(os.path.isfile(self.site_path(url)), url)

    def test_fixed_site_root_paths_of_the_worker_resolve(self):
        text = read_text(os.path.join(PAGE, "worker.js"))
        paths = SITE_FILE_REF_RE.findall(text)
        self.assertTrue(paths, "worker.js names no site-root file")
        for path in paths:
            self.assertFalse(is_external(path), path)
            self.assertTrue(os.path.isfile(self.site_path(path)), path)


CSS_URL_RE = re.compile(r"url\(\s*['\"]?([^'\")\s]+)['\"]?\s*\)")
FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]*\}", re.DOTALL)


class StylesheetUrlTests(WebSiteCase):
    def css_urls(self, text):
        return [url for url in CSS_URL_RE.findall(text) if not url.startswith("data:")]

    def test_local_stylesheet_urls_resolve_to_files_of_the_site(self):
        text = read_text(self.site_path("style.css"))
        urls = self.css_urls(text)
        self.assertTrue(urls, "style.css references no local file (the bundled font)")
        for url in urls:
            self.assertFalse(is_external(url), url)
            path = urllib.parse.urlsplit(url).path
            self.assertTrue(os.path.isfile(self.site_path(path)), url)

    def test_font_face_sources_and_stylesheet_urls_are_not_external(self):
        text = read_text(self.site_path("style.css"))
        faces = FONT_FACE_RE.findall(text)
        self.assertTrue(faces, "style.css has no @font-face")
        for face in faces:
            for url in self.css_urls(face):
                self.assertFalse(is_external(url), url)
        for url in self.css_urls(text):
            self.assertFalse(is_external(url), url)
        self.assertNotRegex(text, r"@import\s+(url\(\s*)?['\"]?(https?:)?//")

    def test_preloaded_local_font_resolves(self):
        parser = html.parser.HTMLParser()
        hrefs = []
        parser.handle_starttag = lambda tag, attrs: hrefs.append(dict(attrs).get("href", "")) \
            if tag == "link" and dict(attrs).get("rel") == "preload" else None
        parser.feed(read_text(self.site_path("index.html")))
        for href in hrefs:
            self.assertFalse(is_external(href), href)
            self.assertTrue(os.path.isfile(self.site_path(urllib.parse.urlsplit(href).path)), href)


class ExternalUrlTests(WebSiteCase):
    def test_external_script_and_stylesheet_are_pinned_and_carry_sri(self):
        refs = self.index_refs()
        external = [attrs for attrs in refs.scripts + refs.stylesheets
                    if is_external(attrs.get("src", attrs.get("href", "")))]
        self.assertTrue(external, "index.html loads no external code or style")
        for attrs in external:
            url = attrs.get("src", attrs.get("href", ""))
            self.assertTrue(url.startswith("https://"), url)
            self.assertTrue(pinned_path(url), url)
            self.assertTrue(has_valid_sri(attrs.get("integrity", "")), url)
            self.assertIn("crossorigin", attrs, url)

    def test_urls_in_page_scripts_are_https_and_pinned(self):
        for name in ("app.js", "worker.js"):
            text = read_text(os.path.join(PAGE, name))
            values = js_string_constants(text)
            for literal in JS_URL_RE.findall(text):
                self.assertTrue(literal.startswith("https://"), "%s: %s" % (name, literal))
                if literal.endswith("@"):
                    # A version joined in at run time: a resolved constant must carry it in its path.
                    joined = [value for value in values.values() if value.startswith(literal)]
                    self.assertTrue(any(pinned_path(value) for value in joined), "%s: %s" % (name, literal))
                else:
                    self.assertTrue(pinned_path(literal), "%s: %s" % (name, literal))
            for value in values.values():
                if value.startswith("https://"):
                    self.assertTrue(pinned_path(value), "%s: %s" % (name, value))

    def test_pyodide_url_passed_to_import_and_loadpyodide_carries_the_pinned_version(self):
        text = read_text(os.path.join(PAGE, "worker.js"))
        values = js_string_constants(text)
        version = values.get("PYODIDE_VERSION", "")
        self.assertRegex(version, r"^\d+\.\d+\.\d+$", "worker.js has no PYODIDE_VERSION constant")
        imported = [values.get(name, "") for name in IMPORT_ARG_RE.findall(text)]
        loaded = [values.get(name, "") for name in LOAD_INDEX_RE.findall(text)]
        self.assertTrue(imported, "worker.js has no import(<constant>) of the Pyodide module")
        self.assertTrue(loaded, "worker.js has no loadPyodide({ indexURL: <constant> }) call")
        for url in imported + loaded:
            self.assertTrue(url.startswith("https://"), url)
            self.assertIn("@%s/" % version, urllib.parse.urlsplit(url).path, url)


if __name__ == "__main__":
    unittest.main()
