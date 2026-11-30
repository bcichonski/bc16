# Progress — 124 stdmem allocator without the dsdi side effect

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Helpers in `stdmema.basm`, allocator rewritten in B | — | High | Done | opus, started 19:56Z, finished 20:05Z; A1 (owner) sent to the running agent mid-task instead of a reset; helpers mseeknode + mstackptr (+3 = CAL frame); old/new heap trace byte-identical; guard PASS; unit PASS, happy 54 + bdos 89 PASS (agent) |
| T2 | e2e test of allocate / free / compact / `mtotal` | T1 | Medium | Done | sonnet, started 20:05Z, finished 20:19Z; test_e2e_stdmem (bdos, ~4 s, relations only); found: malloc needs size+4 free, so a same-size realloc does not reuse a freed chunk (pre-existing behaviour) |
| T3 | Docs, design decision, code-size record | T1 | Low | Done | haiku, started 20:05Z, finished 20:09Z; C15; code_size rows: calc +312, texted +309, theodore +312 B; one makedisc 'texted.sectors is empty' (likely concurrent build with T2), rerun passed |
