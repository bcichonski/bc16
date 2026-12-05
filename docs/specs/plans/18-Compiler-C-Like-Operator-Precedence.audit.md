# #18 operator-precedence audit (T2)

Command (repo root): `python3 docs/analysis/07-measurements/precedence_audit.py` (about 30 s).
Base ref: `origin/master` = `f3c5e3cf8257cf72762803cef7d8232044928a05` (old grammar) against the working tree (C precedence, T1).
Self-check on a scratch file (`x <- #p + 1;`, `if (p & 1 = 0)`, `x <- !x + 1;`, `x <- p < 1 && x < 2;`, `x <- p || x && p;`, `return x << 1 | 2;`): all six reported.

## Report

```
# base origin/master (f3c5e3c) vs working tree
src/bc/code/expressions.b: skipped (parses with neither grammar)
src/bdos/stdmem.b:98: old ((Pnext && count) > 0) / new (Pnext && (count > 0))
docs/01-emulator.md:339: old (hi << (8 | lo)) / new ((hi << 8) | lo)
docs/03-compiler.md:125: old !((x + 1)) / new (!(x) + 1)
docs/03-compiler.md:125: old #((p + 1)) / new (#(p) + 1)
docs/03-compiler.md:137: old ((x & 1) = 0) / new (x & (1 = 0))
docs/specs/memory/design-decisions.md:101: old (track << (8 | sector)) / new ((track << 8) | sector)
docs/specs/memory/design-decisions.md:101: old (handle << (8 | count)) / new ((handle << 8) | count)
docs/specs/memory/design-decisions.md:1289: old !((x + 1)) / new (!(x) + 1)
docs/specs/memory/design-decisions.md:1300: old EXPRESSION_CALL(if, [((Pnext && count) > 0)]) / new EXPRESSION_CALL(if, [(Pnext && (count > 0))])
docs/specs/memory/design-decisions.md:1302: old !((a = b)) / new (!(a) = b)
docs/specs/memory/design-decisions.md:1468: old (role = ((boot | catalog) | system)) / new (((role = boot) | catalog) | system)
src/bc/CLAUDE.md:128: old !((x + 1)) / new (!(x) + 1)
src/bc/CLAUDE.md:128: old #((p + 1)) / new (#(p) + 1)
src/bc/CLAUDE.md:129: old ((x & 1) = 0) / new (x & (1 = 0))
src/bdos/CLAUDE.md:108: old ((a > (0 && b)) = 1) / new ((a > 0) && (b = 1))
summary: 3847 sources scanned, 826 parsed, 3021 skipped, 15 differences
```

Trees: `(a op b)` binary, `op(x)` unary; `!((x + 1))` is `!` applied to the old whole-rest operand.

## Verdicts

| Hit | Verdict |
| :--- | :--- |
| `src/bdos/stdmem.b:98` `if (Pnext && count > 0)` | **Kept (D4).** Old `(Pnext && count) > 0`, new `Pnext && (count > 0)`. Both are true exactly when `Pnext` and `count` are non-zero (`&&` is 0/1; unsigned `count > 0` is `count != 0`). The new parse is the intended one. The only hit in any `.b`/`.h` file, so no source was changed. |
| `src/bc/code/expressions.b` | Skipped: parses with neither grammar (`5 + 8 * 7 - 3` is not a program), not compiled by anything. |
| Python test snippets (`bc_condition_tests.py`, `test_e2e_conditions.py`, ...) | No hit: T1 already parenthesised the snippets whose parse changes, so none differs any more. |
| `docs/03-compiler.md:125`, `src/bc/CLAUDE.md:128` `!x + 1`, `#p + 1` | Docs quirk text describing the old behaviour; T4 rewrites it. |
| `docs/03-compiler.md:137`, `src/bc/CLAUDE.md:129` `x & 1 = 0` | Quirk text (old `(x & 1) = 0`, new C reading `x & (1 = 0)`, D2); T4 rewrites it and recommends parentheses. |
| `docs/specs/memory/design-decisions.md:1289,1300,1302` | Records of the old quirks (`!x + 1`, the stdmem line, `!a = b`); history of the old rules, T4 adds C24 on top. |
| `docs/01-emulator.md:339`, `design-decisions.md:101` `hi << 8 \| lo`, `track << 8 \| sector` | Bit formulas: the old grammar read them as `hi << (8 \| lo)`, the new one reads them the way the formula is meant (`(hi << 8) \| lo`). No change needed. |
| `design-decisions.md:1468` `role = boot \| catalog \| system` | Prose set notation, not B code. No change. |
| `src/bdos/CLAUDE.md:108` `a > 0 && b = 1` | Already the B 1.5 text written by T4 (documents the new C reading); the old grammar parses it differently, as expected. |

No `.b`/`.h` source needed a parenthesis: the full e2e suite is the run-time proof.
