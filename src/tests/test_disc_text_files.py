"""No plain text on a disc: in every src/*.bddmanifest a text source is a TextEd line (kind=text)."""
import glob
import os
import unittest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_SUFFIXES = (".h", ".b", ".basm", ".txt")


def _lines(path):
    with open(path, "r", encoding="utf8") as handle:
        for number, line in enumerate(handle, start=1):
            columns = line.split("#", 1)[0].split()
            if len(columns) >= 2:
                yield number, columns


class DiscTextFilesTests(unittest.TestCase):
    def test_manifests_are_found(self):
        self.assertTrue(glob.glob(os.path.join(SRC, "*.bddmanifest")))

    def test_every_header_and_text_source_is_kind_text(self):
        for path in sorted(glob.glob(os.path.join(SRC, "*.bddmanifest"))):
            for number, columns in _lines(path):
                name, source = columns[0].upper(), columns[1].lower()
                if name.endswith(".H") or source.endswith(TEXT_SUFFIXES):
                    self.assertIn("kind=text", columns[2:], "%s:%d %s" % (os.path.basename(path), number, name))


if __name__ == "__main__":
    unittest.main()
