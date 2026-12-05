# Amendment requests — 32 bcOS: fix .mv dsci, :var_promptbuf

## A1 — 2026-12-05 — requested by verifier

contradiction — T1 DoD lists only docs/analysis/04-bcos.md, docs/01-emulator.md, docs/analysis/08-self-hosted-roadmap.md and says "No other doc text changes", but docs/04-bcos.md "Known quirks" (line ~181) still says the s/l/r/e dispatch uses `.mv dsci, :var_promptbuf`; AC-3 ("the analysis no longer list it") and root CLAUDE.md ("update the reference page when behaviour changes") require removing/rewording that bullet; add docs/04-bcos.md to T1 DoD — verifier round 1, grep `dsci` docs/04-bcos.md:181, file untouched by git diff
