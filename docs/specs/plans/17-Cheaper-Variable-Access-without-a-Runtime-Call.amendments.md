# Amendment requests — #17 Cheaper Variable Access without a Runtime Call

## A1 — 2026-12-03 — requested by owner (mid-run, after a side-agent note)

- contradiction — D6 ("size only, size and speed move together") does not hold for inline access: the measured inline sequences are 3–8× larger than a call but skip the runtime call, so size and speed move in opposite directions. Owner: "ok, measure both". Restore the speed measurement (emulator instructions per access and per real run) and include it in the write-up — evidence: T1 output (I1 20–25 B, I2 11–16 B per access vs 5 B / 3 B), owner message 2026-12-03.
