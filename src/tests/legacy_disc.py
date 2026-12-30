"""The frozen legacy system disc: os.bdd of the bc64-v2.0 release (plain module, not a test).

See src/bc64/testdata/legacy/README.md.
"""
import gzip
import hashlib
import os

import e2e_harness as h

ARCHIVE = os.path.join(h.TESTDATA, "legacy", "os-bc64-v2.0.bdd.gz")
SHA256 = "102aec6af62453ceeff8d464007052f98abec8dccf3b3ba3a4233a2b523a14cb"


def unpack_to(path, archive=ARCHIVE):
    """Unpack the legacy disc into path and return it; AssertionError when the bytes are not the released ones."""
    with gzip.open(archive, "rb") as handle:
        image = handle.read()
    digest = hashlib.sha256(image).hexdigest()
    if digest != SHA256:
        raise AssertionError("legacy disc %s has SHA-256 %s, expected %s" % (archive, digest, SHA256))
    with open(path, "wb") as handle:
        handle.write(image)
    return path
