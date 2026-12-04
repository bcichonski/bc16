# Amendment requests — #212

## A1 — 2026-12-04 — requested by owner (mid-run, after PR #221 opened)
missing-task — warn when an inner-block declaration shadows an outer local or parameter ("i think we need at least a warning if shadowing occurs, because it will not use the variable declared in outerscope") — owner note on the D1 shadowing rule; shadowing stays legal (AC 3), the compiler reports it on stderr
