# BCC pass-1 corpus family (T7)

Modules: `test_e2e_bcc64_bcc_corpus_libs_1..3`, `..._programs_1..3`, `..._texted`; helper `src/tests/e2e_bcc_corpus_lib.py`.
Run per module: `run_tests.py --group e2e --module <name> --jobs 1 --no-build --timings FILE`.

Finding: every corpus source is one emulator session (`bcc b:<name>`) whose cost is the BCC compile on the BC64
(about 80 s per source). The only work shared between sessions is the boot to the `A>` prompt, measured at 0.8 s
(`h.run_session` with the script `exit`, load 5.5). Merging the sources of a module into one session would save about
that 0.8 s per source (1 % of the module) and would lose the per-file instruction budget and the per-file failure
isolation. Under the rule "a change that does not lower a module's time is not made" nothing is changed: the helper
and the seven modules are untouched, every corpus source stays checked (D-8).

| Path | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/tests/test_e2e_bcc64_bcc_corpus_libs_1.py :: BccCorpusLibs1Tests.test_tok_equals_bc_tok` | repeated-setup | keep (boot is 0.8 s of about 80 s per source; compile work is per source, not shareable) | 5 sources, whole module 399.0 s at `--jobs 1`, load 8.65 at start and 5.51 at end; no change, so no "after" |
| `src/tests/test_e2e_bcc64_bcc_corpus_libs_2.py`, `..._libs_3.py`, `..._programs_1..3.py`, `..._texted.py` | repeated-setup | keep (same reason: one distinct compile per source) | not re-timed (unchanged; the family follows from libs_1: one BCC compile per source) |
| `src/tests/e2e_bcc_corpus_lib.py :: run_bcc / check_identity / host_tok` | repeated-setup | keep | the host `bc --tok` oracle per source is seconds; the emulator compile is the cost |
