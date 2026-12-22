# Amendments — 63 MemBus

## A1 — 2026-12-22 — requested by verifier

SPEC unachievable-requirement — T4 Definition of Done (plan:351) requires the measurement "on an otherwise idle machine"; the sbx sandbox is shared with other sessions (/proc/loadavg 1.47–2.08 during Series B), so an idle machine cannot be guaranteed and a rework cannot meet it; round-2 verifier: "CODE T4 — The final benchmark still fails the idle-machine requirement. Series B was interleaved but ran alongside other sessions, and the report explicitly records Idle machine: not met." — evidence: scratchpad/t4/t4-results.md:36–42,112–113 (12-round ABAB interleaved series, load recorded before/after each run, all samples reported)
