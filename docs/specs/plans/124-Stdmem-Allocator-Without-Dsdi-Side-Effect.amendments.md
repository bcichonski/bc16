# Amendment requests — 124

## A1 — 2026-11-30 — requested by owner (review of D3)
contradiction — D3 carries mseek's second result in the runtime scratch cell `sys_seektmp`: a hidden dependency on runtime internals, the same fragility #124 removes. Make the behaviour explicit instead: one helper returns the node (mseek's csci, or csci − 4 when csci = dsdi in the end case) and B derives the free address from the node's next field — evidence: runtime.basm mseek returns csci = N, dsdi = #(N+2) ≠ 0 in the fit case and csci = dsdi = T + 4 with #(T+2) = 0 in the end case.
