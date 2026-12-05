# Progress — 207 BLINK link tables too small for BASM2/BASM

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Move and re-size BLINK's tables (memory map in blink.h, #heap) | — | Medium | Done | rework r1 done (comment fixed, unit PASS); (verifier): header comment shift 0x2800→0x1800; sonnet 18:45 UTC. Earlier: sonnet, started 2026-12-05 17:45, finished 18:01 UTC; test-guard PASS; wave verify (unit + e2e quick --changed) PASS; measured var stack 65 B, CPU low 0xffab, #heap 0xb400/BL_VARS 0xb600 kept |
| T2 | e2e: BLINK links BASM2 and BASM byte-identical to blink.py (two SLOW modules) | T1 | Medium | Done | sonnet, started 2026-12-05 18:10, finished 18:23 UTC; basm2 112 s, basm 128 s alone; test-guard PASS (allow test_areas/e2e_areas); unit PASS, e2e quick PASS (agent) |
| T3 | Docs: capacities, memory map, largest link, C19 update, fill script | T1 | Low | Done | rework r2: BASM size 24,420→24,566 after merging #160 (haiku); haiku, started 2026-12-05 18:10, finished 18:13 UTC; rework r1: out-of-scope docs/05 BASM2 name-table edit reverted (same agent). Open: blink.h comment says tables moved by 0x2800, real shift is 0x1800 (T1 file) |
