# BC64 documentation

BC64 is an imaginary 8-bit computer that exists only as an emulator, with its own complete
software stack, all in this repository. The current build targets **bc128**. See the [disc and profile guide](../README.md#getting-started) for legacy releases.

| Page | Covers |
|---|---|
| [01-emulator.md](01-emulator.md) | the Python emulator, the bc8186 and bc8183 CPUs (registers, flags, stack frames) and the emulated devices: keyboard, printer, tape recorder, clock, random generator, floppy drives |
| [02-assembler.md](02-assembler.md) | `bc81asmc`: assembly syntax, directives, full instruction set with encodings, `.btap` output |
| [03-compiler.md](03-compiler.md) | `bc`: the B language (types, operators, statements, functions), preprocessor, code generation model, libraries |
| [04-bcos.md](04-bcos.md) | bcOS 1.3 ROM monitor: boot, command line, tape format, `os_metacall` system call table |
| [05-bdos.md](05-bdos.md) | bdos 1.5 for bc128: boot loader, memory map, BFS disk format, bdio API, shell, disc utilities, building `os.bdd` |
| [06-bcc64.md](06-bcc64.md) | the BC64 toolchain written in B (`src/bcc64/`): the shared modules RDR, PRE and BOFW, BASM, BLINK and the compiler passes BCC, BCC2 and BCC3 |
| [07-toolchain-design.md](07-toolchain-design.md) | why the toolchain on the BC64 is built as it is: discs, memory and speed budgets, `.TOK` and `.IR`, mixing B and assembly, the object format, the linker algorithm, programs bigger than memory |
| [08-web-console.md](08-web-console.md) | why the web console is built as it is: Pyodide in a Web Worker, the sliced loop and the keyboard rewind, media at a prompt, UX principles |

Pages 01–06 are the reference for each component; 07 and 08 explain the design behind them.

The next development steps, **bc64-2** (a new CPU, memory, devices, OS, toolchain, language, tools and games), are analysed
in [analysis/](analysis/README.md). It is a proposal for the owner, not a plan of record.

Project process files:

| Path | Purpose |
|---|---|
| [specs/memory/design-decisions.md](specs/memory/design-decisions.md) | standing design decisions and conventions, global and per component |
| [specs/plans/](specs/plans/) | spec plans for stories (`TEMPLATE.md` is the skeleton) |
| [CHANGELOG.md](CHANGELOG.md) | completed stories, newest first; the format and tags are in [changelog-entry-template.md](changelog-entry-template.md) |

## How the pieces fit

```
  B source (.b) ──bc──► .basm ──bc81asmc──► .btap ──ftool──► .b81 ROM / disk sectors
                                                               │
  bc64.py emulator ◄── bcOS ROM at 0x0000 ──boots──► bdos from os.bdd ──runs──► .PRG at 0x4000
```

Quick start (needs Python >= 3.10; in a venv run `pip install -e .` once from the repo root), from `src/`. The ROM and
`os.bdd` are build outputs: build first (`./buildos && ./buildtools && ./buildapps && ./makedisc`) or use the bc64 Release zip:

```bash
bc64 bc81asmc/bcOS/bcos_v1_3_0.b81              # at the "Disk A name:" prompt enter: os.bdd
python bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81    # the same without installing the commands (needs parsy)
```
