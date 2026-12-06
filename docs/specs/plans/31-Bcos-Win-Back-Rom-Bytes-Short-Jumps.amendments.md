# Amendment requests — 31 bcOS: win back ROM bytes

## A1 — 2026-12-06 — requested by owner (side note "its merged, resync")
- wrong-fact — D3 / Source Conflict Log say #30's asserts are not on master; #30 merged (PR #243, 4c72105) and the branch is rebased onto it, so `bcos.basm` now asserts os_metacall, os_metatab, os_bdiocall_slot, os_vartab and user_mem <= 0x0d80 at build time — evidence: `git log origin/master` 7071b2c; bcos.basm asserts pass after rebase (user_mem 0x0d38)
- missing-task — T1's new `src/bc81asmc/tests/bc81asmc_bcos_layout_tests.py` duplicates #30's `bc81asmc_bcos_asserts_tests.py` + the in-source asserts; remove it (added on this branch, not a baseline test) and point docs/analysis/04-bcos.md at the asserts instead — evidence: both check the same four addresses and user_mem <= 0x0d80
