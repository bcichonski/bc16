# bc64-2: the compilers and the linker (bc, BCC, BLINK)

Part of the [bc64-2 analysis](README.md). The language itself (what B should gain, and whether an easier language is
worth building) is [06-language.md](06-language.md); this page is about the programs that compile and link it. The design
of the toolchain on the machine is [07-toolchain-design.md](../07-toolchain-design.md).

## Where they stand

| Tool | Runs on | State |
|---|---|---|
| `bc` (Python, parsy) | host | the reference compiler for B 1.5: flat (`.basm`), object (`--obj`), `--tok`, `--ir`; dead-code elimination; the oracle every BC64 tool is tested against ([03-compiler.md](../03-compiler.md)) |
| `blink.py` | host | the reference linker; links every disc program, `BDOS.SYS` and (with `--rom`) the bcOS ROM |
| BCC, BCC2, BCC3 | BC64 | `.B` → `.TOK` → `.IR` → `.O`, each 20–21 KB of a 30,640-byte budget, output byte-identical to the host's ([06-bcc64.md](../06-bcc64.md)) |
| BLINK | BC64 | one program, two passes, dead-code elimination by section; at most 254 sections per link (#236) |

Measured costs on the machine (natively, about 0.5 M instructions/s):

| Job | Instructions | Note |
|---|---|---|
| compile `helloworld` (TextEd + three passes) | 14.9 M | budget 30 M |
| link `helloworld` | 10.4 M | budget 15 M |
| BCC on `ls.b` | 98 M | 38 M of it is the `#define` lookup in PRE (#249) |
| compile `texted.b` (three passes) | 362 M | 880 s natively |
| link `BDOS.SYS` | — | 133 s |

What a user meets: four commands per build (`bcc`, `bcc2`, `bcc3`, `blink`; chaining is #132), minutes per real
program, only the first error, error positions as TextEd line numbers (good) but the host `bc` reports preprocessed
lines (#28), and a 254-section ceiling in BLINK that the compiler's own size is approaching (#236).

## The constraint that shapes everything: two compilers, one output

Every language or code-generation change is implemented **twice** (Python `bc` and B BCC/BCC2/BCC3) and must produce the
same bytes. This is the project's strongest test, and also its biggest cost multiplier. Three ways to live with it in
bc64-2:

| Option | How | Cost | Verdict |
|---|---|---|---|
| A. Keep both, byte-identical (today) | every change in `bc` first, then BCC*; identity tests over the corpus (IR and objects) | ×2 implementation plus the coordination across three passes and the formats; in return the strongest regression test the project has | **keep through the bc8186 experiment and B 1.6/1.7**; add execution tests (the program runs and prints the right thing) and tests that a mixed-target link is refused |
| B. BCC becomes the reference; `bc` is retired to a bootstrap | the host runs BCC under the emulator to build everything | host builds get slower; needs a reproducible clean rebuild from a pinned bootstrap | revisit only after a clean rebuild with a pinned bootstrap works and its turnaround is measured ([02-emulator.md](02-emulator.md)) |
| C. Host-only features | `bc` gains features BCC never sees (like `--asm-extensions`, C18) | ×1, but the BC64 cannot build that code | only for host conveniences, never for the language |

The recommendation is A, with B as the long-term direction once the emulator is fast: it is the classic bootstrap
(the native compiler compiles itself) and halves the cost of every later language feature.

## Proposals

### 1. Usability (no CPU change)

*Owner, 2026-12-15: chaining and the build script are out of the route with the dropped bc64 1.1; the PRE hash,
the errors, BLINK sections and runtime checks are bc64+ step 1.7.*

- **Chaining (#132)**: `bcc hello` runs `bcc2`, `bcc3` and `blink` when each one succeeds (bdos 1.2's `bdio_chain`,
  [03-bcos-bdos.md](03-bcos-bdos.md#1-process-chaining-scripts-redirection)). A flag stops after a pass (`bcc -c` = no link).
- **Speed of PRE (#249)**: a hash of the `#define` table. Shared with BASM; on `ls.b` it removes most of 38 M of 98 M.
- **Precompiled headers**: `BDIOH.HP` and friends, loaded with one read.
- **Errors**: up to N errors per pass instead of the first one where recovery is cheap (BCC's lexer errors, BCC2's
  undeclared names); the host `bc` reports the original file and line (#28), as BCC already does.
- **BLINK sections** (#236): two-byte section numbers in BLINK's tables. The compiler is the first program likely to cross
  254; the fix is in BLINK and `blink.py` together.
- **Runtime checks that end the program, not the machine** (#230): the D19 mechanism for the remaining halts.
- **A build script**: a `.BAT` that compiles and links a multi-module project (`make`-like dependency checks need file
  dates, catalog v2).

### 2. Code generation for the bc8186

The big change, after the CPU exists. It starts as a **prototype under ABI v2** in which `xsxi` mirrors the current stack
head, so BCC2's offsets and the IR stay as they are; ABI v3 follows only if the measurements ask for it
([01-machine.md](01-machine.md#the-abi-a-prototype-under-abi-v2-first-abi-v3-only-if-it-pays)):

| Today (ABI v2) | With the bc8186 |
|---|---|
| variable read: `cal :vg16_m2` (3 B, short entry, C21) or `mov a, off` + `cal :stackvar8gt16` (5 B); about 30 instructions executed | `mov csci, #[xsxi-0x02]` (3 B), one instruction |
| variable write: `cal :vs16_*` or `mov a, off` + `cal :stackvar8st16` | `mov #[xsxi-0x02], csci` (3 B) |
| prologue / epilogue: `mov a, F` + `cal :stackheadrll8` and the reverse | unchanged in the prototype (the runtime routine also loads `xsxi`); `enter`/`leave` only with ABI v3, as separate IR ops for a frame and for the temporary space around nested arguments, since `ENTER`/`LEAVE` mean both today |
| compares through `eq16`/`gt16` or `sub` + flags | `cmp csci, dsdi` / `cmp csci, imm16` and a flag branch (C22) |
| `memcpy`, `memset`, string copies | `cpl` / `cpr`, `fil` (the library picks `cpr` when the target is above an overlapping source) |

- **Where it lands:** `bc_ast.py`'s templates (host), BCC3's templates (B) and the runtime. In the prototype BCC2 and
  the `.IR` do not change: the IR ops (`LDVB`, `LDVW`, `STVB`, `STVW`, `DEREF`, …) already say *what* to do and carry
  offsets from the current stack head, which `xsxi` mirrors; BCC3 picks the bytes. Offsets beyond the 8-bit displacement
  use the 16-bit constant form (4 bytes). This is
  the payoff of the IR design: one pass changes, the oracle (`bc --ir`) stays as it is.
- **Selected by a flag** (`bc --cpu bc8186`, a `CPU` record from the IR into the object) so bc64 builds stay possible.
- **The runtime** (`runtime.basm`) gets a bc8186 variant (with `.if`, [04-basm.md](04-basm.md#3-conditional-assembly-and-macros)),
  much smaller: most of the variable-access entries disappear.
- **C21's 8-entry table** in BLINK and #220 (linker-provided short entries) become unnecessary for bc8186 code; keep
  them for bc64 code.
- **Measure:** `scripts/code_size.py` rows per program, and the instructions of the `texted.b` compile, before and after.
  The size gain may be small (variable access is 3 B either way for short offsets); the speed gain is the point.
- **What the prototype measured (experiment A, #215, 2026-12-21):** the host `bc --obj --cpu bc8186` templates for the
  four variable ops, with `xsxi` mirroring the stack head, cut the guest instructions of the `texted.b` compile by
  61.36 %, the `BDOS.SYS` link by 60.70 % and a boot by 53.83 %, and made the linked images 6-9 % smaller (`BDOS.SYS`
  -9.05 %). The speed gain is the point, as expected; the size gain turned out not to be negligible. All 8,851
  generated frame accesses use the short offset; 1,024 `fhrll8` call sites remain. Constant stores, the address form,
  register offsets and the prologue/epilogue share were not measured. The numbers and the M5 decision (owner, 2026-12-22: promote `E3` and `E6`) are in
  [01-machine.md](01-machine.md#experiment-a-results-215). The IR and BCC2 did not change, and the recorded IR is
  identical for both CPUs.

### 3. Optimisation on top of the templates

The host compiler optimises a little (constant operands, commutative swaps, C4); BCC3 copies it exactly. Further work,
in order of payoff per cost, each one landing in `bc` and BCC3 together:

1. **Peephole rules in the template expander**: a store followed by a load of the same slot; `psh`/`pop` pairs around
   a constant; a jump to the next instruction. A handful of rules over a sliding window of two templates, cheap in BCC3.
2. **Keep the last value in `csci`** across statements where the IR proves it (`x <- y; z <- x;`). Needs a small IR
   annotation from BCC2.
3. **`#optimize` for hot paths** (#172): inline the runtime routines in marked functions.
4. **Register variables**: one local per function kept in `esei`, the bc8186's general-purpose pair. Probably not worth the
   complexity on this machine.

### 4. BLINK

- **Overlays** ([07-toolchain-design.md](../07-toolchain-design.md#programs-bigger-than-memory)): a root at `0x6000`
  and overlay files loaded into one region, with linker-generated stubs. It is the way past 40 KB for an editor, a game
  or the BASIC interpreter's statements. With banking, overlays can be loaded into a bank page instead of from disc.
- **Library archives** (`LIBB.L`: concatenated objects with an index), so a link opens one file instead of ten.
- **A map file on the machine** (`blink -m`), with the second write handle.

### 5. Self-hosting

"The tools build their own sources on the BC64" was the optional last phase of the old roadmap. It is a good milestone for
bc64-2, not for bc64: the sources of BCC2 alone take minutes per pass today, and the full toolchain is about 20 sources and
40 objects. With chaining, a RAM disc, the PRE hash and bc8186 code (estimated 3–10× together), a full rebuild on the
machine becomes an evening, not a week. Proof: the tools built on the BC64 are byte-identical to the host-built ones.

## Order

1. Record the three passes' total instructions on `texted.b` (the baseline; no profiler).
2. bc8186 code generation in `bc`, then BCC3: the new versions emit bc8186 code only (owner, 2026-12-15); the runtime
   for the bc8186; measure.
3. The PRE hash (#249), #236, #28, #230 (bc64+ step 1.7).
4. Peephole rules; `#optimize` (#172).
5. Overlays and archives in BLINK and `blink.py` when a program needs them (the BASIC interpreter is the likely first).
6. Self-hosting as the bc64-2 toolchain milestone.

## Risks

| Risk | Mitigation |
|---|---|
| BCC3 outgrows its budget | one template set only (bc8186, owner 2026-12-15); bc8183 builds are the bc64 releases' binaries |
| byte-identity across two compilers slows every feature | accept it for code generation; plan option B (BCC as the reference) after the emulator pass |
| an ABI v3 mistake is frozen into every object | design the ABI in a decision record first, with the assembly-module rules (G16 v3), and build one library with it before the compiler switches |
