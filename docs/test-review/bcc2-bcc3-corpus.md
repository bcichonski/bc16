# Review T8: BCC2 and BCC3 corpus family

Measured on the machine shared with other sessions (`--jobs 1`, load logged).

| Item | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/tests/e2e_bcc2_lib.py`, `src/tests/e2e_bcc3_lib.py` (`check_identity`, `run_bcc2`, `run_bcc3`) | repeated-setup | keep (no gain) | One emulator session per corpus source. Measured on this machine (load 11 to 12): the boot of the BCC disc is 0.9 s, the host `bc --tok/--ir` (or `--ir/--obj`) oracle 0.4 to 0.8 s, one BCC2 compile of `std` 22.4 s. Sharing one boot over the 9 sources of a module would save about 8 s of 325 s (2.5 %, below the load noise) and the host oracle work is per source anyway. A change that does not lower the module's time is not made. Sharing would also lose the per-source failure isolation (one hang or instruction-limit stop would hide the rest). |
| `src/tests/test_e2e_bcc64_bcc2_corpus_libs.py :: Bcc2CorpusLibsTests` | repeated-setup | keep (no gain) | Whole module before: 325.0 s (load 2.98 at start, 10.88 at end); after: unchanged (no change made). Time is the BCC2 compile on the emulator, which is the work under test. |
| `src/tests/test_e2e_bcc64_bcc2_corpus_programs_1.py`, `..._programs_2.py`, `..._texted.py`, `src/tests/test_e2e_bcc64_bcc3_corpus_libs.py`, `..._programs_1.py`, `..._programs_2.py`, `..._texted.py` | repeated-setup | keep (no gain) | Same structure and same cost split as the BCC2 libs module (one compile per source dominates, boot about 2.5 %). Identity is kept for every source (D-8). The split into modules for parallelism stays. |
| `src/tests/e2e_bcc2_probe.py`, `src/tests/e2e_bcc3_probe.py` | repeated-setup | keep | Only build the probe source text; no session of their own. `test_bcc2_probe_ops.py` and `test_bcc3_probe_ops.py` import them unchanged. |
| `src/tests/test_e2e_bcc64_bcc2_hello.py`, `..._bcc2_probe.py`, `..._bcc3_hello.py`, `..._bcc3_probe.py`, `..._bcc3_session.py`, `..._bcc_parts.py` | duplicate | keep | Importers of the helpers; each session proves a different rule (hello, op probe, session behaviour). No two compile the same input for the same assertion that was found, so nothing is merged. |
