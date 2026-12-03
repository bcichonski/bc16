# Progress — 209 Re-baseline compiler pass sizes, disc space and speed

Plan revision: A2
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Measurement script and doc 07 density + appendix | — | Medium | Done | sonnet, started 20:33, finished 08:15 (overrun: idle pause); guard PASS; unit green |
| T2 | Doc 07: three programs (hard limit), levers, one-disc plan, speed, risks | T1, T5 | High | Done | A1: re-plan; A0 partial six-program edits are in commit 675893d and must be replaced; opus, started 11:59, finished 12:04; rebuilt from master + T1/T5; BCC2 keeps 10.3 KB data (plan said 13); guard PASS; unit green (agent); commit 68ca767 |
| T3 | Decision C20, roadmap 08 and analysis README | T2 | Medium | Done | A1: A0's C20/08 edits (six programs) must be rewritten; sonnet, started 12:04, finished 12:07; C20 rewritten in place (free on master); 08 steps 50–53 → BCC/BCC2/BCC3; README unchanged; guard PASS; unit green (agent) |
| T5 | Lever measurement scripts and doc 07 "where generated code goes" | T1 | Medium | Done | A1: new; sonnet, started 11:55, finished 11:58; merged into generated.py; negative offsets 51–62 % (plan said 22–28 %), doc uses script numbers; guard PASS; unit green (agent) |
| T4 | Draft the #106–#108 issue updates | T2 | Low | Done | A1: new program mapping; haiku, started 12:04, finished 12:12; owner to confirm: link budget checked inside #108 full-session test; #107 extra-pass remedy dropped |
