# Progress: 303 Emulator Performance Pass

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
|---|---|---|---|---|---|
| T1 | Byte-identity tool for two emulator trees | — | Medium | Done | codex first; started 17:39Z ; finished 17:44Z; 11/12 planted bugs caught, 12th caught by test_cpu_stack_bounds; wave verified PASS; rework r1 (09:09Z) codex: hard-coded ROM name skips the sessions silently: fixed |
| T2 | Native and Chrome measurement tools | — | Medium | Done | sonnet (codex: not buildable, needs Chrome + network); started 17:39Z ; finished 17:44Z, 55 tests OK, texted compile not run by the agent, orchestrator proves it; wave verified PASS; rework r2 (09:19Z) sonnet: browser left running on launch timeout: fixed |
| T3 | Row 1: registers as plain ints with thin views | T1, T2 | High | Done | opus; started 17:51Z ; finished 19:08Z; link 1.25x native, 1.24x Chrome; ~55 min lost to a self-matching busy check; PASS |
| T4 | Row 2: flags as one int | T3 | Medium | Done | sonnet (codex: not buildable, Chrome + scratch trees); started 19:08Z; finished 19:22Z; link 1.21x native, 1.15x Chrome; PASS; rework r2 (09:19Z) sonnet: flag matrix misses call, ret, block: fixed |
| T5 | Row 3: 256-entry decode table | T4 | High | Done | opus; started 19:22Z; finished 19:36Z; link 1.08x native (5 pairs, 0.89-1.34, not well resolved), Chrome 1.00x; PASS |
| T6 | Row 4: fetch inlined into the handlers | T5 | High | Done | opus; started 19:36Z; finished 19:56Z; link 2.13x native (5 pairs, 2.04-2.71), Chrome 2.17x; rows 1-4 vs master 3.84x; PASS; rework r1 (09:09Z) opus: small-bus fetch fault cases missing: fixed; rework r2 (09:19Z) opus: duplicate reads, SS width, stack check, bus on miss paths: fixed |
| T7 | Row 5: fast loop and run_traced | T6 | Medium | Done | sonnet (codex: not buildable); started 19:56Z; finished 20:04Z; link 1.28x native (5 pairs, 1.16-1.34), Chrome 1.27x; traced speed unchanged; PASS; rework r1 (09:09Z) sonnet: unlimited run capped at sys.maxsize: fixed |
| T8 | Row 6: device dispatch by 16-entry lists | T7 | Low | Done | haiku; started 20:04Z; finished 20:11Z; link 1.03x native (5 pairs, 0.85-1.49, noise), Chrome 1.12x (one pair); PASS |
| T9 | Before/after measurements and docs | T8 | Medium | Done | sonnet; orchestrator runs story.sh for the measurement; started 20:11Z ; finished 2026-12-29; compile 4.73x native / 5.1x Chrome, link 5.18x / 4.4x; host suspended during one Chrome run, extra pair run; rework r1 (09:09Z) sonnet: three doc findings: fixed; rework r2 (09:19Z) sonnet: measured commit, boot ratio, digest, stale speed: fixed |
