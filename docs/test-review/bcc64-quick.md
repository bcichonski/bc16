# Review: non-slow bcc64 modules (#319 T12)

Candidates: the non-slow `test_e2e_basm*` and `test_e2e_bcc64_*` modules listed for T12. Rows follow the
[README](README.md) format; unlisted candidates were reviewed and need nothing.

## Method

An e2e session costs its executed instructions (the emulator interprets them, about 0.4 M instructions per second under
the counting launcher): booting and loading `BASM.PRG` are small. Merging sessions that differ only in their commands
was tried on `test_e2e_basm_cli` (3 sessions into 1: 10 634 642 instructions before, 10 692 898 after; the CPU time
stayed 31 to 33 s), the instruction count did not drop, so that change was **reverted**. The same merge shape on
`test_e2e_basm_frame` and `test_e2e_bcc64_bcc2_smoke` was written, not measured separately, and reverted on the strength
of that result (rule: a change that
does not lower a module's time is not made). What does cost is a **repeated compile of the same source**: the three
`hello` modules compile `helloworld.b` once for the speed or identity check and once more for the "old output file is
replaced" check. Those pairs are merged into one session.

CPU seconds (`user` of one `python3 -m unittest <module>` process, `--jobs 1`; the wall equals it) measured back to back,
old file from `git show HEAD`, new file in the tree; `/proc/loadavg` (1-minute) logged at the start of each run. The CPU
time of a single process does not depend on the load as the wall time does (the machine is shared by parallel agents).
The `bcc` module was timed under the instruction-counting launcher on both sides (the counter slows both alike).

## Changes

| Module / test | Category | Decision | Reason | Before s | After s | Load |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| `test_e2e_bcc64_bcc_hello.py :: BccHelloTests.test_helloworld_with_headers_only_on_a`, `.test_old_tok_is_replaced` | repeated-setup | merge | both compile `helloworld.b` with the same `check_identity` assertions; one session now has the headers on A only and an old .TOK on B (the .TOK must be replaced, zero padding after the new one). Rules kept: headers found on A (same test), old .TOK replaced (same assertions, same session); the speed test `test_helloworld_equals_bc_tok_within_12_million_instructions` and `test_no_argument_prints_usage_and_writes_nothing` unchanged. New name `test_helloworld_with_headers_only_on_a_replaces_an_old_tok`. | 75.9 | 48.0 | 4.2 / 4.5 |
| `test_e2e_bcc64_bcc2_hello.py :: Bcc2HelloTests.test_old_ir_is_replaced` | repeated-setup | merge | the old-.IR session was a third emulator session of the same hello chain; the chain session (`bcc` then `bcc2`, counted) now has the old .IR on B and asserts it is replaced by `check_ir` (equal to the host's, zero padding). The share of BCC2 includes the delete of the old file, a few thousand instructions, against the 10 M limit (`lib2.BCC2_MAX_INSTRUCTIONS`).  | 69.5 | 54.1 | 2.8 / 2.6 |
| `test_e2e_bcc64_bcc3_hello.py :: Bcc3HelloTests.test_old_o_is_replaced` | repeated-setup | merge | same: the old-.O session was a second bcc3 session of hello; the speed session (`b:` then `bcc3 b:hello`) has the old .O on B and asserts replacement through `check_object`. The 8 M limit (`BCC3_MAX_INSTRUCTIONS`) holds with the delete in the share.  | 24.5 | 11.6 | 3.1 / 2.8 |

Family total (the three modules): 169.9 s to 113.7 s CPU, minus 56 s (33 %).

## Reviewed, no change

| Module | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `test_e2e_basm_cli.py` | repeated-setup | keep (measured, no gain) | 3 sessions merged into 1 gave the same instruction count (10.63 M before, 10.69 M after): boot and loads are not the cost; reverted. |
| `test_e2e_basm_frame.py` | repeated-setup | keep (merge tried, reverted) | 2 sessions on the same discs; merged into one and reverted: the cli measurement shows a boot is not what costs. |
| `test_e2e_bcc64_bcc2_smoke.py` | repeated-setup | keep (merge tried, reverted) | the usage session boots and runs one tiny command; folded into the smoke session and reverted for the same reason as the cli one. |
| `test_e2e_basm2_errors.py`, `test_e2e_basm2_order.py` (mixin) | repeated-setup | keep (already one session) | the mixin runs all cases in one BASM session; the host-oracle test runs on the host only. |
| `test_e2e_basm_assert.py`, `_errors.py`, `_af_pairs.py`, `_parts.py`, `_user_errors.py`, `test_e2e_basm2_forms_generated.py`, `test_e2e_bcc64_bcc_parts.py`, `_bcc_errors.py`, `_bcc2_errors.py`, `_bcc3_errors.py`, `_bcc3_session.py`, `_bcc_join.py`, `_bcc3_forms.py`, `_blink_errors.py` | repeated-setup | keep (already one session per rule set) | one test or one session carries all cases; the time is the instructions of the cases themselves. `test_e2e_basm_user_errors` runs two sessions on different system discs (texted on the OS disc, basm on basm.bdd): not mergeable. |
| `test_e2e_basm_obj_fixkinds.py`, `_obj_forms.py`, `_obj_forms_all.py` | repeated-setup | keep (already one session) | each has one test that calls `assert_identical`, which runs one basm + basm2 emulator session (`BasmObjMixin.assemble`, in `test_e2e_basm_obj.py`, owned by T9) on a single source, then compares with the host oracle. No repeated setup to share; every source kept. |
| `test_e2e_bcc64_bcc2_smoke.py`, `_bcc3_smoke.py` | repeated-setup | keep | one session per source, each source a different rule (empty bodies, statements with a warning). |
Names of the HAPPY tests (`test_helloworld_chain_equals_bc_ir_within_10_million_instructions`, `test_helloworld_equals_bc_obj_within_8_million_instructions`) are unchanged.
