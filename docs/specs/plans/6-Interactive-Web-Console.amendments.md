# Amendments — #6 Interactive web console

## A1 — 2026-12-10 — requested by T2

- test-conflict src/tests/e2e_areas.py — T2 must add `.github/workflows/pages.yml` to the first RULES entry of src/tests/e2e_areas.py (T2 pointer, D8, §2 change table line 128), a one-line data change to the area selector (not a test case). test-guard protects every path under src/tests/, and T2 lists Tests to modify: None, so the wave barrier reverted it. Evidence: diff `-      "src/bc/code_size.csv"), NONE),` → `+      ".github/workflows/pages.yml", "src/bc/code_size.csv"), NONE),`; test-guard log /tmp/test-guard.1796927736.log.

## A2 — 2026-12-10 — requested by T5

- missing-input — T5 must write "the PR closing #6, in the column's existing style" into the step 7 Done cell of docs/analysis/10-web-console-roadmap.md (line 54; steps 1–6 use `#NNN` PR numbers), but that PR is opened only in /grind finalize after implementation, so no number exists while T5 runs. Evidence: `gh pr list --head ai/feature/6-interactive-web-console-browser-pages` returns []; step 7 cell is still `–`; status line 12 reads "steps 1 to 6 are done; step 7 is in progress". T4 passed all 5 AC (scratchpad t4-report.md).
