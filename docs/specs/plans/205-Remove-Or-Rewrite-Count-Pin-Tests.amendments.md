## A1 — 2026-12-23 — requested by verifier

SPEC wrong-fact — Amend D3 and T2 to preserve catalog-name uniqueness when removing the exact catalog assertions. The covering helper collapses duplicate names before comparison and permits equal entry numbers. An extra shorter entry preceding the genuine entry with the same name and number can satisfy its increasing-end check, losing coverage required by AC 3 — src/tests/test_e2e_disc.py:27–38,46–50 and plan §2.4:179–182. No gate log demonstrates this mutation.
