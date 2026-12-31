"""Unit tests of legacy_disc: the frozen disc unpacks to the released bytes, changed bytes are rejected."""
import gzip
import hashlib
import os
import tempfile
import unittest

import e2e_harness as h
import legacy_disc


class LegacyDiscTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.target = os.path.join(self.tmp, "legacy.bdd")

    def test_unpacks_the_released_bytes(self):
        self.assertEqual(legacy_disc.unpack_to(self.target), self.target)
        self.assertEqual(hashlib.sha256(h.read_bytes(self.target)).hexdigest(), legacy_disc.SHA256)

    def test_changed_bytes_are_rejected(self):
        with gzip.open(legacy_disc.ARCHIVE, "rb") as handle:
            image = bytearray(handle.read())
        image[-1] ^= 1
        changed = os.path.join(self.tmp, "changed.gz")
        with gzip.open(changed, "wb") as handle:
            handle.write(bytes(image))
        with self.assertRaises(AssertionError):
            legacy_disc.unpack_to(self.target, changed)
        self.assertFalse(os.path.exists(self.target))


if __name__ == "__main__":
    unittest.main()
