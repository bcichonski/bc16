# Self-hosted toolchain: delivery order (roadmap, 2026-11-19)

The step-by-step order of work for roadmap items 8 and 9: an assembler, a linker and a B
compiler running on the BC64. The design and the reasons are in
[07-self-hosted-compiler.md](07-self-hosted-compiler.md); this page is only the order, and
each step is a GitHub issue. All new issues carry the `self-compiler` label.

The order is: **fixes** (emulator, assembler, compiler, bdos) → **host assembler writes `.o`**
→ **assembler on the BC64** → **linker on the BC64** → **re-plan with measured sizes** (phase 3.1)
→ **compiler passes** → chaining.

The "Done" column marks finished steps with the PR that closed the issue (status on
2026-12-09: phases 0–4 are done. Phase 3.1's last open exit criterion is closed by the measured
sizes of BCC, BCC2 and BCC3 in doc 07 (see its exit check). Phase 5 (#132, chaining) is next;
no step is in progress).

Work one step at a time, top to bottom. Steps inside the same phase and track can sometimes
run in parallel (the "Track" column), but every step depends only on steps above it.

## Phase 0: fixes

Settle the machine, the assembler's encodings and the B language **before** anything is
frozen: the runtime in `runtime.basm`, the encoder that BASM copies, and the code templates
that BCC3 copies.

| Step | Done | Issue | Track | What | Why it comes first |
|---|:-:|---|---|---|---|
| 1 | ✅ #134 | #111 | bdos | a new file overwrites an existing one after `rm`; `ls` free count | data loss; every compile creates and deletes files |
| 2 | ✅ #135 | #15 | compiler | golden code-generation tests and size tracking | the safety net for every later host change |
| 3 | ✅ #137 | #4 | emulator | `jrx` negation bit, division by zero, FDD state typo | every `if`/`while` uses `jrx`; the linker encodes it |
| 4 | ✅ #139 | #53 | emulator | zero flag from the unwrapped result | runtime comparison helpers depend on flags |
| 5 | ✅ #143 | #54 | emulator | overflow/carry semantics, borrow. **Decided (2026-11-20):** `C` = unsigned carry/borrow, `O` = signed overflow ([E13](../specs/memory/design-decisions.md)) | same |
| 6 | ✅ #141 | #55 | emulator | `shl`/`shr` flags. **Decided (2026-11-20):** `Z`/`N` from the stored result, `C` = last bit shifted out, `O` = a 1 bit shifted out for `shl` and 0 for `shr`; the same for 16-bit (E12) | same |
| 6a | ✅ #181 | #161 | emulator | `O` after `shl` becomes signed overflow, as after `add` (E13); `shr` keeps `O` = 0. Added 2026-11-23: E12 was decided before E13, so today `shl a, 1` and `add a, a` set different `O` | same; the flags are frozen at step 31 |
| 7 | ✅ #147 | #56 | emulator + assembler | register forms of `shl`/`shr`. **Settled (2026-11-22):** no code change; register counts use the long form `58 ro` ([E15](../specs/memory/design-decisions.md)) | an encoding decision BASM must copy |
| 8 | ✅ #138 | #57 | emulator + assembler | 16-bit pair ops ignore the second operand. **Decided (2026-11-19):** the CPU keeps the implied second pair (`csci`→`dsdi`, `dsdi`→`csci`, `af`→`csci`) and the assembler enforces it; BASM must apply the same rule | same |
| 9 | ✅ #140 | #58 | emulator + assembler | 16-bit results in `A:F`. **Decided (2026-11-20):** `af` stays allowed as a 16-bit destination and the CPU is unchanged: `A` gets the high byte of the result, `F` the flags, and the low byte is lost. Use `csci` or `dsdi` for 16-bit arithmetic ([E14](../specs/memory/design-decisions.md)) | same |
| 10 | ✅ #144 | #59 | emulator | confirm `RET` behaviour with push frames. **Decided (2026-11-20):** two push frames on top make a computed jump (`psh lo; psh hi; ret`); a single push frame or an unknown tag stops the CPU like `KIL` (E4) | before the ABI is frozen |
| 11 | ✅ #142 | #64 | assembler | a label at address `0x0000` is "not defined" | **blocker for `--obj`**: every section starts at offset 0 |
| 12 | ✅ #151 | #65 | assembler | fix-ups after a second `.org`. **Decided (2026-11-22):** a second `.org`, or one after code or a label, is an error (A10) | object files allow `.org` only on the first line |
| 13 | ✅ #145 | #66 | assembler | `inc af` / `dec af` don't parse | BASM copies the grammar |
| 14 | ✅ #152 | #67 | assembler | `clr af` crashes. `clr` is a relative call; `clr af` is rejected with a clear message (A9) | same |
| 15 | ✅ #153 | #11 | assembler | `out #r, imm` encoding (owner decided: fix): `Dr HH`, port register `a`, `ci` or `di` only (A11) | same |
| 16 | ✅ #149 | #103 | assembler | a label on a line of its own | needed by #104 |
| 17 | ✅ #148 | #19 | compiler | token-based `#define` | PRE (shared by BASM and BCC) uses the same rule |
| 18 | ✅ #169 | #20 | compiler | `return` anywhere | implemented once, the same in BCC2 |
| 19 | ✅ #167 | #104 | compiler | no `nop` at labels and function starts | the template set BCC3 copies |
| 20 | ✅ #164 | #68 | compiler | undeclared variable crashes | errors, not crashes, in the oracle |
| 21 | ✅ #154 | #69 | compiler | unknown-operator error crashes | same |
| 22 | ✅ #177 | #29 | compiler | runtime clean-up | before the runtime moves to `runtime.basm` |
| 23 | ✅ #173 | #16 | compiler | **host `bc` drops unused functions and runtime routines** | BASM and BLINK are built by `bc`; BASM's 25–30 KB estimate is close to the 32,640-byte file limit. Split the runtime so each piece becomes one `.sect` in #116 |
| 24 | ✅ – | #34 | compiler | spike: hot-path helpers inline, private or ROM. Spike PR #171 closed unmerged (2026-11-23); the owner chose a `#optimize` directive instead, filed as #172. Issue #34 closed without a PR | if inlined, the templates change; must be before #131 |
| 25 | ✅ #170 | #41 | bdos | reuse freed disc space. **Decided:** a new file goes in the largest free gap; writing past it is `disc full` (`0xf3`) ([D12](../specs/memory/design-decisions.md)) | every compile leaves 20–30 KB of holes; replaces the `pack` utility of the earlier plan |
| 26 | ✅ #150 | #73 | bdos | `cp` never makes the copy (already fixed by #37; regression tests added) | needed to move `.O` and `.PRG` files between discs |
| 27 | ✅ #155 | #82 | bdos | `strnextword` never returns 0. One `strnextword` that returns the NUL address, never 0 (D9) | every new tool's "no name → usage" check |
| 28 | ✅ #156 | #38 | bdos | bdio error codes. One code per meaning; `BDIO_FOPEN_FDD_NOT_READY` = `0xe1`, `0xe5` retired | the new tools report them; it's an ABI |
| 29 | ✅ #168 | #43 | bdos | shared argument parsing (`[d:]name`) | BASM, BLINK and BCC parse the same arguments |
| 30 | ✅ #163 | #112 | ftool | `importtext` / `exporttext` | e2e tests put sources on a disc in texted format |

Optional in this phase: #61 (DMA address `0xf0xx` read as PING; ✅ #174), #5 (shared ISA table
(✅ #179); the disassembler, which helps test BASM's encoder, was split into #178), #9 (listing
and symbol map: helps read byte-identical diffs; ✅ #184).

Not in this plan: #18 (precedence; ✅ #241 done anyway, B 1.5 with C precedence, C24, before any BCC code), #21–#26 (language
features: each would have to be built twice), #27, #28, #33. #17 was here too; it moved to
phase 3.1 (step 48b) on 2026-12-02.

**Exit:** the e2e suite passes; `rm` then create keeps other files intact and reuses the
freed space; every program is smaller after #16 and the sizes are recorded.

**Exit check (2026-11-24, master `5f78ace`):** all three criteria are met. The full
`run_tests.py` passes (1248 unit and 133 e2e tests), with one expected failure: the bcOS
tape round trip in `test_e2e_bcos.py` (#62), which is not a phase 0 step.
`test_e2e_rm_alloc` and `test_e2e_alloc_gap` cover `rm` then create.
All 18 programs in `src/bc/code_size.csv` are smaller after #16 (total 105367 → 77385 bytes).
Two steps were still open then: 6a (#161) and 24 (#34, see above). 6a changes the flags, so it
had to land before step 31 froze them. Both closed later (6a by #181 on 2026-11-24, before
step 31; #34 closed in favour of #172), so phase 0 is complete.

## Phase 1: the host assembler writes object files

| Step | Done | Issue | What |
|---|:-:|---|---|
| 31 | ✅ #183 | #113 | BOF v1 object format and the ABI recorded as design decisions; `SECTSTAT`/`SECTABS` section records decided |
| 32 | ✅ #186 | #114 | `bc81asmc`: `#include` / `#define` from `.h` files, `#link` |
| 33 | ✅ #187 | #115 | `bc81asmc --obj`: `.global`, `.extern`, `.sect`, every fix-up kind, a `.o` dump |
| 34 | ✅ #190 | #116 | `runtime.basm`: the runtime as an assembly source, one section per routine |
| 35 | ✅ #189 | #117 | `blink.py`, the reference linker |

**Exit:** an assembly-only program (`runtime.basm` + `hello.basm`) assembled with `--obj`,
linked by `blink.py`, runs on the emulator.

**Exit check (2026-11-30):** met. `src/tests/test_e2e_blink.py` assembles `runtime.basm` and
an assembly-only hello with `--obj`, links them with `blink.py` and runs the result from the
shell (#117). Follow-up, not blocking: #188 (two-pass `--obj`, so the declare-before-use rule
of A14 can go).

## Phase 2: the assembler on the BC64

| Step | Done | Issue | What |
|---|:-:|---|---|
| 36 | ✅ #182 | #118 | shared B modules: texted reader (RDR), preprocessor (PRE), object writer (BOFW) |
| 37 | ✅ #197 | #119 | `BASM.PRG`, starting with a size spike. #118 measured B at ~27–30 bytes per line: RDR + PRE + BOFW + `std`/`bdosh` already take ~26.7 KB of the 32,640-byte limit, so the spike must choose passes, asm modules or overlays. **Chosen:** two programs, `basm` and `basm2`, joined by a `.BAI` file (C16); linked, `BASM.PRG` is 32,371 bytes (269 left) and `BASM2.PRG` 28,745 |

**Exit:** `runtime.basm` and sample modules assembled on the BC64 are byte-identical to
`bc81asmc --obj`; an assembly program goes texted → `basm` → `blink.py` → runs.

**Exit check (2026-12-02):** met. `src/tests/test_e2e_basm_obj_runtime.py` assembles
`runtime.basm` with `basm` + `basm2` on the BC64 and compares the object with `bc81asmc --obj`
(up to `END`); `test_e2e_basm_lib_1.py` … `_6.py` do the same for the library modules.
`test_e2e_basm_workflow.py` types a program in TextEd, assembles it with `basm`/`basm2`,
links it with `blink.py` and runs it. Finding: `BASM.PRG` has only 269 bytes of room below the
PRG limit, so any growth must move to `basm2` or a shared module.

## Phase 3: B objects on the host, then the linker on the BC64

Steps 38–45 don't depend on phase 2 and can run in parallel with it.

| Step | Done | Issue | What |
|---|:-:|---|---|
| 38 | ✅ #185 | #120 | `bc`: raw-byte `asm` statement and `#link` |
| 39 | ✅ #191 | #121 | `bc --obj`: `F_name` symbols, externals from prototypes, a section per function |
| 40 | ✅ #194 | #122 | the 30 assembly routines with a B header move to `.basm` modules |
| 41 | ✅ #195 | #123 | `printf` as an assembly module (variadic ABI) |
| 42 | ✅ #196 | #124 | `stdmem` allocator without the `dsdi` side effect |
| 43 | ✅ #199 | #125 | bdio entry stub + B dispatcher, the rest of the `asm` in bdos |
| 44 | ✅ #203 | #126 | libraries split into `.h` + `.o`; every disc program and `BDOS.SYS` linked by `blink.py` |
| 45 | ✅ #193 | #127 | remove `asm "…"` from `bc`. **Decided (2026-11-30, owner):** keep it as a host-only extension behind `--asm-extensions`, not usable in shared code ([C18](../specs/memory/design-decisions.md)) |
| 46 | ✅ #202 | #128 | shell search path: active drive, then A. **Delivered:** the active drive, then the other drive (A from B, B from A); `X:NAME` searches only X (D14) |
| 47 | ✅ #204 | #129 | development disc and assembler disc. **Delivered:** `bcc.bdd` (compiler disc), `basm.bdd`, `work.bdd`, all TextEd, in the release zip (D16); `bdostools` renamed `bdostls` |
| 48 | ✅ #206 | #105 | **`BLINK.PRG`**, the linker on the BC64 |

**Exit:** host-built `HELLO.O` + library objects linked on the BC64 give the same bytes as
`blink.py`.

**Exit check (2026-12-02):** met. `src/tests/test_e2e_bcc64_blink.py` links a host-built
`HELLO.O` with `RUNTIME.O` and the library objects of `bcc.bdd` on the BC64 and compares
`HELLO.PRG` with `blink.py`'s image, then runs it; `test_e2e_bcc64_blink_link.py` (two modules,
and `CHA`) and `test_e2e_bcc64_blink_bdos.py` (`BDOS.SYS`) do the same for bigger links.
Findings for phase 4: BLINK is 27,217 bytes (estimate 8–11 KB) and links `BDOS.SYS` in about
133 s of emulator time. With BLINK on it, the compiler disc `bcc.bdd` has 179 free sectors
of 832 (BLINK took 213), and the three BCC passes go on the same disc (each adds its line to
`bcc.bddmanifest`): at BLINK's size each they do not fit, so #106–#108 have to plan the disc
space too. Phase 3.1 (#209) decides the answer (owner, 2026-12-03): three programs on one
double-sided development disc, after the code-size step ([C20](../specs/memory/design-decisions.md)). B code is ~30 bytes per statement (~17 per
source line), so the passes need size spikes and will likely put hot loops in `.basm`
modules, as BASM did (`basma`, `basm2a`, #125).
Gap found after the exit: BLINK's link tables are sized for `BDOS.SYS` and can't link BASM2
(#207). It and the findings above are handled in phase 3.1.

## Phase 3.1: re-plan before the compiler

Added 2026-12-02, after phase 3. BASM and BLINK were the first B tools of real size, and
both came out 2–3× bigger than doc 07 planned: B code is ~30 bytes per statement (~17 per
source line), not 12 per line;
BLINK is 27,217 B against 8–11 KB; BASM needed two programs and `BASM.PRG` has 269 B left.
The compiler passes (#106–#108) used the old estimates, and the compiler disc has no
room for them; #209 re-plans them (three programs, one double-sided development disc, see C20;
decided by the owner). BLINK, the phase 3 deliverable, can't link BASM2 (#207), so the toolchain
can't link itself on the BC64. This phase fixes the plan, and the gaps that get more
expensive once BCC3 copies the code templates, before any pass is written.

| Step | Done | Issue | Track | What | Why now |
|---|:-:|---|---|---|---|
| 48a | ✅ #217 | #209 | plan | re-baseline pass sizes with measured density; decide the pass count (≥ 2 KB headroom per program), the disc plan for a compile and a speed budget; update doc 07 and #106–#108 | the estimates are 2–3× low; BCC2 alone may reach the file limit |
| 48b | ✅ – | #17 | compiler | spike, then decide, the code model: variable access without a runtime call. Was "not in this plan". **Decided (2026-12-05, owner): not done**; closed without a PR (spike PR #218 closed unmerged): an inline model is impossible without longer code or new CPU instructions | the only lever that shrinks all generated code; after #108 copies the templates it must be done twice |
| 48c | ✅ #233 | #136 | compiler | decide what B `/` and `%` do on division by zero. Was "needed before step 31" and missed. **Decided:** E10 kept; a divisor that may be 0 calls `divc`/`modc`, which end the program with fatal `0xfd` (C23); a fatal in a program returns to the bdos shell (D19) | changes the templates BCC3 copies |
| 48d | ✅ #225 | #188 | assembler | decide: two-pass `--obj` now, or drop it | `.o` files are 1.7–1.9× the code (disc space for 48a); every new `.basm` module written under A14 makes it harder |
| 48e | ✅ #237 | #207 | blink | BLINK links the largest tool (BASM2, BASM), byte-identical to `blink.py` | phase 3 exit was met with `BDOS.SYS` only; the passes will be at least as big |
| 48f | ✅ #226, #227, #234, #231 | #158 (✅ #226), #166 (✅ #227), #165 (✅ #234), #159 (✅ #231) | bdos | `format` wipes A when no drive is given; `format -q b:` fails; `cp` leaves the shell on the source drive; `ls` free count | phase 4 e2e runs use `format`, `cp` and `ls`; #158 loses data |
| 48g | ✅ #219 | #211 | compiler | the callee moves the frame, not the caller (G16 ABI change; runtime and every hand-written `.basm` follow in the same PR), ~−15 % code | frame moves around calls are 19 % of generated code |
| 48h | ✅ #221 | #212 | compiler | inner-block locals in the function frame; addresses loaded straight into `ds:di`, ~−2–3 % | the frame layout of 48g; no code for `{ }` |
| 48i | ✅ #224 | #213 | compiler | branch on compare flags; compare against an immediate without `psh`/`pop`, ~−5–6 % | 8 wasted bytes per conditional on a compare |
| 48j | ✅ #222 | #214 | compiler | short variable access: runtime entries with the offset built in (3 B instead of 5), ~−12 % | variable access is ~36 % of generated code |
| 48k | ✅ #238 | #216 | bdos, emulator | logically double-sided discs: 128 tracks, 1,856 free sectors. Old 128 KB images are **not** supported (owner, D20): every disc the repo builds is 256 KB | passes + BLINK + libraries (~900–985 sectors after 48g–48j) don't fit the 832 of one disc |

48a comes first: 48b and 48d feed its numbers, and its decisions set the size and disc
criteria of #106–#108. 48b–48f can run in parallel.

**Code-size step (48g–48j)**, added 2026-12-03 by the owner after #209's measurement of
where generated bytes go (BLINK, BASM, BASM2, texted). Together about −30 % of generated
code for every B program, BDOS.SYS included; the compiler passes are planned on the result.
They run in order 48g → 48h → 48i → 48j, each with its own `code_size.csv` row, so each
number measures one change; 48j picks its offsets after 48g/48h change the frame layout.
48j is the runtime-call answer to #17's size question (48b stays the decision on an
inline register model). Byte constants for byte stores are not done (owner: not worth it).
A 2-byte frame-relative load/store instruction is recorded for a next-generation CPU only
(#215), not for the current BC64.

*Result (2026-12-05).* 48g −10.6 % (all programs), 48h −2.4 %, 48j −5.1 %, 48i −6.7 %. Measured
on single programs from before 48g to after 48i: BDOS.SYS 19,009 → 14,291 B (−24.8 %), BLINK
27,217 → 19,990 B (−26.6 %), BASM 32,371 → 24,378 B (−24.7 %), BASM2 28,745 → 21,499 B (−25.2 %;
48d later added 533 B). That is short of the ~−30 %: 48j gave −5.1 % instead of ~−12 %, because
BLINK's tables cap it at 8 entries (each table ≤ 80 % on the BDOS.SYS link, owner #214 A4). The
wider entry set waits for linker-provided entries (#220). 48j also moved BLINK's `#heap` to
0xcc00 and enlarged `BL_SYMS` (512 B) and `BL_REFS` (2,880 B), which matters for 48e (#207).
The doc 07 size table is not yet re-measured after 48g–48j (an exit criterion).

*48b (#17).* The spike PR #218 measured the models (#214-style entries −11 to −12 % size; inline
models +103 to +140 % size, −38 to −44 % instructions) and was closed unmerged on 2026-12-04.
The owner closed #17 on 2026-12-05 as not done: an inline model is impossible without longer
code or new CPU instructions. #214's entries (48j) stay the size lever; #220 widens them.

*48c (#136).* Division by zero is now a runtime check: `cal :divc`/`:modc` costs 1 byte more per
site than `div`/`mod`, only where the divisor may be 0 (a non-zero constant stays inline).
Follow-ups: #230 (more runtime checks that return to the shell, open), #232 (bcOS `upchar` misses
`z`; ✅ #280).

*48e (#207).* BLINK links BASM2 and BASM byte-identical to `blink.py`
(`test_e2e_bcc64_blink_basm2`, `test_e2e_bcc64_blink_basm`), with no denser format, streaming or
second program: `#heap` moved down to `0xb400` into the room 48g–48j freed (about 1.4 KB is left
for BLINK's code) and the tables were re-sized to 16,608 B. The BASM link, the largest so far,
fills at most 78 % of a table (sections 195 of 250). **Finding for phase 4:** section numbers
are one byte, so a link holds at most 250 sections, and a ~30 KB compiler pass is estimated at
~245; #236 (two-byte section numbers) may be needed before #106–#108 are linked.

*48k (#216).* Discs are 256 KB; the used-sector map is 256 B at `0x5e00`, the file buffers
moved to `0x5c00` (D20). Measured free sectors on the built discs: os 1,599, utils 1,728,
bcc 987, basm 1,401, work 1,856.

*48d (#188).* Decided and done: two-pass `--obj` (#225). `.o`/code ratio is now 1.01 for `.org`
files and 1.42–1.68 for B objects (was 1.56–1.89).

**Double-sided discs (48k, #216)**, added 2026-12-03: tracks 64–127 count as the second
side, only logically (the emulator doesn't model sides). Catalog entries, drive commands,
positions and the boot loader already fit; the changes are the disc constants, the
used-sector map (256 B, it must move from `0x5f00`) and the emulator's image size. It puts
every development tool on one disc, so a compile needs no disc swaps; #40 is not needed for
that. 48k is independent of 48g–48j and can run in parallel.

Optional in this phase: #198 (`.assert` in BASM; ✅ #242), #32/#62 (the bcOS
tape round trip, the one expected failure since phase 0; #32 is fixed by #228, #62 by the
end-of-tape status in #240, and the round trip's `l <addr>` problem is still open as #239), #160
(✅ #235: `cal af`, `jmp t, af` and `jrx t, af` are rejected by `bc81asmc` and BASM). Outside
the plan, bcOS also got build-time asserts for its ROM contract addresses (#30, ✅ #243) and
50 ROM bytes back (#31, ✅ #244).

**Exit:** doc 07 has measured pass sizes, a pass count with headroom, a disc plan and a speed
budget, and #106–#108 carry them in their criteria; #17, #136 and #188 are decided (done or
explicitly not done); BLINK on the BC64 links BASM2 byte-identical to `blink.py`; #158 is fixed;
#211–#214 are done and the size table of doc 07 is re-measured after them; discs are
double-sided (#216).

**Exit check (2026-12-06, master `04fe1be`):** not fully met; one criterion is open.
- Met: doc 07 has the re-baselined pass sizes, the three-program count with its 30,640 B
  budget, the disc plan and the speed budget (#209, C20), and #106–#108 carry them.
- Met: #17 (not done), #136 (done, C23) and #188 (done, two-pass) are decided.
- Met: BLINK on the BC64 links BASM2 and BASM byte-identical to `blink.py`
  (`test_e2e_bcc64_blink_basm2`, `test_e2e_bcc64_blink_basm`).
- Met: #158 is fixed (#226); #211–#214 are done, each with its `code_size.csv` row; discs are
  double-sided (`test_e2e_double_sided`).
- **Open:** doc 07's size table ("The three programs", "After #211–#214") is still the
  −30–35 % estimate, not re-measured. The measured step gave about −25 % on BDOS.SYS, BLINK,
  BASM and BASM2 (see *Result* above), so the "after" column is likely about 5–10 points
  optimistic, and BCC2 is the program at risk. This needs a doc 07 update (or the BCC spike of
  step 50, which replaces the estimates) before #107 relies on those numbers.

**Exit check (2026-12-09):** the open criterion is closed by measurement. Doc 07 now gives the
linked sizes of all three programs: BCC 20,836 B (#106), BCC2 20,095 B (#107), BCC3 20,390 B
(#108), each about 10 KB under the 30,640 B budget, so BCC2 was not at risk. Each one has its
`code_size.csv` row. The phase is done.

## Phase 4: the compiler on the BC64

| Step | Done | Issue | What |
|---|:-:|---|---|
| 49 | ✅ #246 | #130 | `bc --tok`, the oracle for BCC |
| 50 | ✅ #248 | #106 | **`BCC.PRG`** (reader, preprocessor and lexer, writes `.TOK`); spike first |
| 51 | ✅ #251 | #131 | `bc --ir`, the oracle for BCC2 |
| 52 | ✅ #254 | #107 | **`BCC2.PRG`** (statements, expressions, symbols and checks, reads `.TOK`, writes `.IR`); the tight program, 30,640 B hard budget |
| 53 | ✅ #256 | #108 | **`BCC3.PRG`**, code generator (`.IR` to `.o`) |

**Exit:** `.TOK`, `.IR` and `.o` from the BC64 are byte-identical to the host's for
`helloworld`, `ls`, `cp`, `rm`, `cha`, `cat`, `texted` and the B parts of the libraries.

**Exit check (2026-12-09, master `c9f65ac`):** met. Each stage is compared byte for byte with
the host on the same corpus: the programs above and nine libraries (`bdio.b` is left out as
BDOS-internal, C28).
- `.TOK`: BCC against `bc --tok` (`test_e2e_bcc64_bcc_corpus_programs_1`–`3`, `_libs_1`–`3`,
  `_texted`).
- `.IR`: BCC2 against `bc --ir` (`test_e2e_bcc64_bcc2_corpus_programs_1`–`2`, `_libs`, `_texted`).
- `.o`: BCC3 against `bc --obj` (`test_e2e_bcc64_bcc3_corpus_programs_1`–`2`, `_libs`, `_texted`).

Beyond the criterion, BCC3's objects link on the BC64 to a `NAME.PRG` equal to the host build
(`test_e2e_bcc64_bcc3_link_1`–`4`). The whole session, from TextEd through `bcc`, `bcc2`, `bcc3` and
`blink`, stays within C20's budgets for `helloworld` (`test_e2e_bcc64_bcc3_session`).

*Findings for phase 5.*
- Each pass deletes its input on success (`.TOK` by BCC2, `.IR` by BCC3), so a chain leaves only
  `.O` and `.PRG`. That is safe in one session because #247 (✅ #255) keeps the catalog compact.
- Compile time is the cost: `texted.b` through the three passes takes 362 M instructions (about
  880 host seconds), and BCC's `#define` lookup is about 38 % of the `ls.b` step.
- Along the way:
  - #60 (✅ #250): a failed disc write is `0xf4 write error`.
  - #257 (✅ #261) and #260 (✅ #262): every BC64 source has lines of at most 80 characters, and
    adjacent string literals join.
  - #252 (✅ #281): oversized sources are split into part files, and the bcOS ROM into `.o`
    modules, so each source fits one disc file for the source discs.
- Still open, not blocking: #236 (one-byte section numbers; the passes are linked by `blink.py`
  on the host) and #220 (linker-provided entries).

## Phase 5 and later

| Step | Done | Issue | What |
|---|:-:|---|---|
| 54 |  | #132 | `bdio_chain`; `bcc NAME` runs all passes and `blink` |
| 55 |  | #44 | batch files in the shell (optional) |
| 56 |  | – | self-hosting: the tools build their own sources on the BC64 (optional; no issue yet) |

## Decisions the owner still has to make

| Where | Decision | Needed before |
|---|---|---|
| ~~#136~~ | ~~`div`/`mod` by zero~~: decided, E10 confirmed; B `/` and `%` check `O` and end the program (C23, D19), done in #233 | step 48c |
| #209 | number of compiler passes, where they go on disc, headroom per program, speed budget: **decided by the owner 2026-12-03, see [C20](../specs/memory/design-decisions.md)** (three programs, one double-sided development disc, ≤ 30,640 B each, compile ≤ 30 M instructions) | step 48a, before #106 |
| ~~#17~~ | ~~code model: inline variable access~~: decided by the owner 2026-12-05, not done (needs longer code or new CPU instructions); see 48b | step 48b |
| ~~#188~~ | ~~two-pass `--obj` now, or drop it~~: decided, two-pass, done in #225 (A14) | step 48d |
| ~~#113~~ | ~~`SECT` flags~~: decided in #113 (G15: SECTSTAT/SECTABS) | step 33 |
| ~~#41~~ | ~~placement of a new file~~: decided in #41 (largest gap, `disc full`, D12); defrag later | step 25 |
| #127 | **Decided (2026-11-30):** `asm "…"` stays as a host-only extension behind `--asm-extensions`, not usable in shared code ([C18](../specs/memory/design-decisions.md)) | step 45 |
| [07](07-self-hosted-compiler.md#risks-and-open-questions) | ~~texted records as the official source format~~: decided in #129 — TextEd records are the official source format (D16) | phase 4 |
| [07](07-self-hosted-compiler.md#risks-and-open-questions) | ~~keep precedence quirks~~: settled by #18 (B 1.5 uses C precedence, C24); is self-hosting a goal | phase 4 |
