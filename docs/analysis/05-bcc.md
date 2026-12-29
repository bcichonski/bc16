# bc64-2: the compilers and the linker (bc, BCC, BLINK)

Part of the [bc64-2 analysis](README.md). The language itself (what B should gain, and whether an easier language is
worth building) is [06-language.md](06-language.md); this page is about the programs that compile and link it. The design
of the toolchain on the machine is [07-toolchain-design.md](../07-toolchain-design.md).

## Where they stand

| Tool | Runs on | State |
|---|---|---|
| `bc` (Python, parsy) | host | the reference compiler for B 1.5: flat (`.basm`), object (`--obj`), `--tok`, `--ir`; dead-code elimination; the oracle every BC64 tool is tested against ([03-compiler.md](../03-compiler.md)) |
| `blink.py` | host | the reference linker; links every disc program, `BDOS.SYS` and (with `--rom`) the bcOS ROM |
| BCC, BCC2, BCC3 | BC64 | `.B` → `.TOK` → `.IR` → `.O`, each under 20 KB after #301, output byte-identical to the host's ([06-bcc64.md](../06-bcc64.md)) |
| BLINK | BC64 | one program, two passes, dead-code elimination by section; at most 254 sections per link (#236) |

Earlier bc64 measurements, before the [bc64+ rebuild](#2-code-generation-for-the-bc8186):

| Job | Instructions | Note |
|---|---|---|
| compile `helloworld` (TextEd + three passes) | 14.9 M | budget 30 M |
| link `helloworld` | 10.4 M | budget 15 M |
| compile `texted.b` (three passes) | 362 M | 880 s natively |
| link `BDOS.SYS` | — | 133 s |

What a user meets: four commands per build (`bcc`, `bcc2`, `bcc3`, `blink`; chaining is #132), minutes per real
program, only the first error, error positions as TextEd line numbers (good) but the host `bc` reported preprocessed
lines until #28 (host part done), and a 254-section ceiling in BLINK that the compiler's own size is approaching (#236).

## The constraint that shapes everything: two compilers, one output

Every language or code-generation change is implemented **twice** (Python `bc` and B BCC/BCC2/BCC3) and must produce the
same bytes. This is the project's strongest test, and also its biggest cost multiplier. Three ways to live with it in
bc64-2:

| Option | How | Cost | Verdict |
|---|---|---|---|
| A. Keep both, byte-identical (today) | every change in `bc` first, then BCC*; identity tests over the corpus (IR and objects) | ×2 implementation plus the coordination across three passes and the formats; in return the strongest regression test the project has | **keep through the bc8186 experiment and B 1.6/1.7**; add execution tests (the program runs and prints the right thing) on the normal build (#301) |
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
- **Speed of PRE (done in #249).** BCC and BASM use the low six bits of the sum of all name bytes to select a chain.
  With the hash, chain walk and comparison in assembly, BCC on `ls.b` fell from 34.35 M to 19.40 M net instructions
  on bc64+. [Lookup alone](../06-bcc64.md#pre-lookup-measurements-249) fell from 14.45 M to 0.14 M.
- **Precompiled headers**: `BDIOH.HP` and friends, loaded with one read.
- **Errors**: up to N errors per pass instead of the first one where recovery is cheap (BCC's lexer errors, BCC2's
  undeclared names); the host `bc` now reports the original file, line and column (#28, host part done); BCC and BCC2 give the file and line, without the column.
- **BLINK sections** (#236): two-byte section numbers in BLINK's tables. The compiler is the first program likely to cross
  254; the fix is in BLINK and `blink.py` together.
- **Runtime checks that end the program, not the machine** (#230): the D19 mechanism for the remaining halts.
- **A build script**: a `.BAT` that compiles and links a multi-module project (`make`-like dependency checks need file
  dates, catalog v2).

### 2. Code generation for the bc8186

**Shipped in #301.** The host `bc` CLI and BCC3 emit only bc8186 code. BCC2 already expresses
variable offsets relative to the current head, including temporary moves around nested calls. The IR
therefore stays unchanged. The host expander and BCC3 use the [same templates](../03-compiler.md#bc8186-code-generation-301)
and produce byte-identical objects. BOF v1 has no CPU record or mixed-link check.

| Operation | bc8183 code before #301 | bc8186 build |
|---|---|---|
| Word read at −2 | `cal :vg16_m2` | `mov csci, #[xsxi-0x02]` |
| Byte store at +1 | `cal :vs8_1` | `mov #[xsxi+0x01], ci` |
| `LDC 5` then `STVW -2` | load 5 into `csci`, then store | `mov #[xsxi-0x02], 0x0005` |
| Variable offset magnitude ≥128 | long runtime call | same call |
| Frame adjustment | move `sys_stackhead` | same helper also sets `xsxi` |

Short loads and stores cover −127 through +127. A byte load also clears `cs`. The shared runtime,
entry stubs and bdio boundaries preserve the mirror under ABI v2. Since #318, an adjacent
`LDC` and short `STVB` or `STVW` give one `E5` (low byte or full word). The same rule handles
arguments and the variadic count. B has no `&x`, so `E4` is assembly only (#341).

Against master `df5847e`, #318 reduced the [`texted.b` compile](../01-emulator.md#performance)
from 84,103,765 to 82,824,659 guest instructions and the [linked BCC3 image](../06-bcc64.md#linked-images-and-room-318)
from 18,616 to 18,078 bytes.

**Earlier results.** The [prototype measurements](01-machine.md#experiment-a-results-215)
covered 8,851 short accesses and no long ones. They did not isolate the cost of frame adjustment.

**Guest instructions.** The [baseline run](../01-emulator.md#performance) compares the #301
bc64+ build with #299 on bc64. The total is the sum of the three compile passes.

| Workload | #299 bc64 | #301 bc64+ | Δ instructions | Δ % |
|---|---:|---:|---:|---:|
| Boot to `A>` | 52,742 | 24,349 | -28,393 | -53.83 % |
| `texted.b` compile, BCC | 247,721,574 | 92,627,816 | -155,093,758 | -62.61 % |
| `texted.b` compile, BCC2 | 43,615,176 | 19,808,311 | -23,806,865 | -54.58 % |
| `texted.b` compile, BCC3 | 77,529,000 | 23,035,275 | -54,493,725 | -70.29 % |
| `texted.b` compile, total | 368,865,750 | 135,471,402 | -233,394,348 | -63.27 % |
| `BDOS.SYS` link with BLINK | 42,028,346 | 12,102,977 | -29,925,369 | -71.20 % |

**Linked sizes.** Against master `6f8767e`, BCC3 fell from 20,390 to 18,657 bytes and BDOS.SYS from
15,168 to 13,788 bytes. All 17 [linked images](../06-bcc64.md#linked-images-and-room-301) shrank.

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

1. Record the three passes' total instructions on `texted.b` (done in #299).
2. Ship bc8186 code generation in `bc` and BCC3 and measure the new runtime (#301, above).
3. The PRE hash (done in #249), #236, #28 (host part done; the BC64 column and caret are left out, D-1), #230 (bc64+ step 1.7).
4. Peephole rules; `#optimize` (#172).
5. Overlays and archives in BLINK and `blink.py` when a program needs them (the BASIC interpreter is the likely first).
6. Self-hosting as the bc64-2 toolchain milestone.

## Risks

| Risk | Mitigation |
|---|---|
| BCC3 outgrows its budget | one template set only (bc8186, owner 2026-12-15); bc8183 builds are the bc64 releases' binaries |
| byte-identity across two compilers slows every feature | accept it for code generation; plan option B (BCC as the reference) after the emulator pass |
| an ABI v3 mistake is frozen into every object | design the ABI in a decision record first, with the assembly-module rules (G16 v3), and build one library with it before the compiler switches |
