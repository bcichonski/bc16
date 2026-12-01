# Amendment requests — 128 bdos Shell Search Path for Programs

## A1 — 2026-12-01 — requested by owner (side-agent note during implementation)
- contradiction — fallback goes to "the other drive", not always to A: active A → also search B; active B → search A — owner answer "the other drive!" to the conflict between the issue ("then A") and the owner's issue comment ("we simply look for the other drive")

## A2 — 2026-12-01 — requested by T1
- wrong-fact — §2.4 step 1 (A1) assumes an empty drive B can be selected and fail quietly; in fact `FloppyDriveV1.check` (src/bc64/bc64_io.py) asks `Disk B name:` for a drive with no disc, reads the answer from the typed input in headless runs (eats the next command line) and creates a blank `<name>.bdd` when the file is missing. A-only sessions (test_e2e_bdos `foo`, bdos_errors golden, bdos_no_texted, theodore_a, utils_solo) would break, and an interactive `A>` typo would prompt for disc B. Evidence: T1's test `test_unknown_name_with_only_a_mounted_is_one_e0` consumed `exit` as the disc name and wrote src/exit.bdd.
