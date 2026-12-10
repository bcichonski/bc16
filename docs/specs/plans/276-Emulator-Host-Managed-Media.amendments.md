# Amendment requests — 276 Emulator host-managed media

## A1 — 2026-12-10 — requested by owner (mid-run side note)
contradiction — Drop D-3: software CMD_EJECT (0xf4) empties the drive in host mode too (close the handle and clear the name, exactly as in prompt mode); the next access is an empty drive (0xe2/0xe3, no prompt). T1 test expectation "software CMD_EJECT keeps the disc" becomes "host mode: insert, CMD_EJECT, access → failure, no prompt"; T2 docs/E18 must say eject empties the drive in both modes. The web console's handling of a software eject is a separate issue, #289 (owner: "no let's web console eject as well but make it another github issue"). — Evidence: owner instruction during /grind #276, 2026-12-10.
