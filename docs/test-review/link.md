# Review: BCC3 link and BLINK-on-the-BC64 family (T10)

Modules: `test_e2e_bcc64_bcc3_link_1..4`, `test_e2e_bcc64_blink`, `…_blink_link`, `…_blink_basm`, `…_blink_basm2`,
`…_blink_bdos`, helpers `e2e_bcc3_link_lib.py` and `blink_tool_link.py`. Categories and decisions: see
[README.md](README.md).

Cause of the cost: `link_session` ran `bcc3 b:<each>` on the BC64 for the program and every library it links, in every
program's own session (std, stdio, strings, ... compiled again and again), then `blink`. The BCC3 corpus modules
(`test_e2e_bcc64_bcc3_corpus_libs`, `…_programs_*`, `…_texted`) already prove that a BCC3 object equals the host object
of the same source, so only the first link needs BCC3 itself.

| Module / test | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/tests/e2e_bcc3_link_lib.py :: link_session` | `repeated-setup`, `duplicate` | `rewrite` | Takes a list of programs for one session; puts the host `src/bdos/<name>.o` of each program and library on B (proven equal to the BCC3 object by the corpus modules) and runs only `blink b:<name>` for each; the programs named in `via_bcc3` still run `bcc3` on the BC64 first. Every check is kept per program: image equals the built `.prg` byte for byte, report size, library objects on B equal A's, no `.IR` left. |
| `src/tests/test_e2e_bcc64_bcc3_link_1.py :: Bcc3Link1Tests.test_hello_prg_equals_built_image_and_runs` | `repeated-setup` | `rewrite` | Keeps the true end-to-end path (D-8): hello is compiled with BCC3 on the BC64 (program and libraries), linked with BLINK and run. The only test that does. |
| `src/tests/test_e2e_bcc64_bcc3_link_1.py :: Bcc3Link1Tests.test_ls_prg_equals_built_image_and_runs` | `repeated-setup` | `rewrite` | ls links host objects (no BCC3 compile) and is still run live. |
| `src/tests/test_e2e_bcc64_bcc3_link_2.py`, `…_3.py` | `repeated-setup` | `merge` | The two programs of a module (cp rm / cha cat) share one session; each stays a subtest with its own checks. |
| `src/tests/test_e2e_bcc64_bcc3_link_4.py` | `repeated-setup` | `rewrite` | texted links host objects; same checks. |
| `src/tests/test_e2e_bcc64_blink.py`, `…_blink_link.py`, `…_blink_basm.py`, `…_blink_basm2.py`, `…_blink_bdos.py`, `src/tests/blink_tool_link.py` | `repeated-setup` | `keep (no repeated work)` | Each test runs one BLINK session on a different object set (hello with the 254-byte string, usage and error, the main/util pair, cha, basm, basm2, bdos); the objects already come from the host build and the host `blink.py` link is a single in-process call. Nothing to share without merging distinct inputs; the `HAPPY` ids stay. |

## Wall times (`--jobs 1` in effect: one module per process, run directly with `python3 -m unittest tests.<module>` from `src/`)

Run unit by unit, the machine shared with other sessions; load is the 1, 5 and 15 minute average at the start.

| Module | Before (s) | Load before | After (s) | Load after |
| :--- | ---: | :--- | ---: | :--- |
| `test_e2e_bcc64_bcc3_link_1` | 582 | 8.07 8.93 7.05 | 135 | 1.04 2.22 3.45 |
| `test_e2e_bcc64_bcc3_link_2` | 750 | 5.66 6.81 7.03 | 123 | 2.48 2.29 3.30 |
| `test_e2e_bcc64_bcc3_link_3` | 640 | 3.86 4.88 5.98 | 134 | 1.38 1.91 3.03 |
| `test_e2e_bcc64_bcc3_link_4` | 495 | 3.29 3.17 4.48 | 93 | 2.06 1.99 2.90 |
| family | 2467 | | 485 | |

The before loads were higher; the change is far larger than the load effect (the BCC3 compiles of the libraries ran per
program before). The blink modules are unchanged (no row of times).
