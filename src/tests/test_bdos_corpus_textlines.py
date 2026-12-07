"""The bdos corpus the BC64 compiler reads (#106) is TextEd text: every line of the sources and of the headers they
#include is at most 80 characters (ftool_text.encode_text takes them unchanged)."""
import os
import re
import unittest

import ftool_text

BDOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bdos")
PROGRAMS = ("helloworld", "ls", "cp", "rm", "cha", "cat", "texted")
LIBRARIES = ("std", "stdio", "strings", "stdmem", "bdostls", "bdosargs", "bdosh", "bdioh", "random")
INCLUDE = re.compile(r"^\s*#include\s+(\S+)\s*$")


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def included_headers(source):
    """Names of the files a source #includes (directive lines only; comments are skipped)."""
    names = []
    for line in read_bytes(source).decode("latin-1").splitlines():
        match = INCLUDE.match(line)
        if match and match.group(1) not in names:
            names.append(match.group(1))
    return names


def corpus_files():
    """Source and header paths of the corpus, each once, sorted."""
    paths = {os.path.join(BDOS, name + ".b") for name in PROGRAMS + LIBRARIES}
    for source in sorted(paths):
        for header in included_headers(source):
            if header.lower().endswith(".h"):
                paths.add(os.path.join(BDOS, header))
    return sorted(paths)


class BdosCorpusTextLinesTests(unittest.TestCase):
    def test_corpus_files_exist(self):
        for path in corpus_files():
            self.assertTrue(os.path.isfile(path), path)

    def test_every_line_is_at_most_80_characters(self):
        for path in corpus_files():
            lines = read_bytes(path).replace(b"\r\n", b"\n").split(b"\n")
            for number, line in enumerate(lines, start=1):
                self.assertLessEqual(len(line), ftool_text.MAX_LINE_LENGTH,
                                     "%s:%d is %d characters" % (os.path.basename(path), number, len(line)))

    def test_every_file_encodes_as_text(self):
        for path in corpus_files():
            try:
                ftool_text.encode_text(read_bytes(path))
            except ftool_text.TextError as error:
                self.fail("%s: %s" % (os.path.basename(path), error))


if __name__ == "__main__":
    unittest.main()
