# Frozen legacy disc

`os-bc64-v2.0.bdd.gz` is `bc64-v2.0/src/os.bdd` from the release asset `bc64-v2.0.zip`, gzip-compressed.
The unpacked file has SHA-256 `102aec6af62453ceeff8d464007052f98abec8dccf3b3ba3a4233a2b523a14cb`.

It is a real legacy system for tests, which the current tools cannot build. It is a frozen input,
not a build output; do not regenerate it. Tests read it through `src/tests/legacy_disc.py`.
