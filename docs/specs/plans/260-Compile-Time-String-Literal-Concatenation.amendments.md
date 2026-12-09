# Amendments — 260 Compile-time string literal concatenation

## A1 — 2026-12-08 — requested by owner (in session)
- contradiction — host grammar allows at most one line break between pieces while `bc --tok`/BCC allow blank and comment-only lines; issue says both compilers accept the syntax "the same way" — owner: "it need to be consistent, make host compiler more forgiving": every path accepts any number of blank or comment-only lines (and token-less directive lines such as #define) between two pieces.

## A2 — 2026-12-09 — requested by T2
- wrong-fact — §3 "size log skipped, estimated ≤ 2 %" — T2 measured BCC.PRG 20,836 → 21,393 B (+557 B, +2.7 %); owner rule: a measured change over 2 % is recorded — add a size-record step (BCC rows only) to T3.
