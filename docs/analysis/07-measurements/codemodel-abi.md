# Code model #17: ABI impact of a reserved `dsdi` frame base (I2)

Date: 2026-12-03. Task T3 of the #17 spec plan. The question: if `dsdi` holds the frame base while a B
function runs (model I2, the plan's §2.4), which hand-written routines does that affect, and can G16 stay
unchanged? This page is an inventory from the sources only. Nothing here was run or measured. The numbers
for I2 come from T1 (`codemodel.py`), and the decision is the owner's.

## How to read the table

- **uses/clobbers `dsdi`**: `yes` when the routine, or a routine it calls, writes `dsdi` (`inc dsdi`,
  `.mv dsdi, ...`, `mov di, ...`, `mov ds, ...`, `pop di`/`pop ds` that set the operand, or a `cal` to a
  routine that does one of these). `no` when it only reads `dsdi` (`mov a, #dsdi`, `sub ds`, `sub di`) or saves and
  restores it with `psh ds`/`psh di` and `pop di`/`pop ds` around its work. The clobber is named in brackets.
- **called from B / calls B**: the B source that reaches the routine. The link is the `#link` line of that
  source, or the `cal :name` that `bc_ast.py` emits.
- **I2 needs**: `nothing` (the routine is unaffected), `caller reloads` (the B caller reloads the base from
  `sys_stackhead` after the call, since the routine may write `dsdi`), or `routine rewrite` (the routine itself
  must change). No routine in this inventory needs a rewrite (see the conclusion).

Two facts from the sources are used by many rows:

1. **The access helpers write `dsdi`.** `stackvar8gt8` and `stackvar8st8` call `stackoffsclc8`, which ends with
   `.mv dsdi, :sys_stackhead` (`runtime.basm` line 358). `.mv` loads the address of the `sys_stackhead` cell, not
   its value, so `dsdi` ends as that address. `stackvar8gt16`, `stackvar8st16` and the `stackvarget16`/`set16`
   forms end with `peek16` or `poke16`, which run `inc dsdi` (`runtime.basm` lines 133 and 122). So every routine that
   reads or writes an argument through `stackvar*` clobbers `dsdi`. `stackheadroll` and `stackheadrll8` (used by
   generated code for scope push and pop, `bc_ast.py` lines 220-259) also end with `.mv dsdi, :sys_stackhead`.
2. **The bcOS dispatcher keeps `dsdi` for its target.** `os_call` (`bcos.basm` line 1320) pushes `a`, `cs`, `ci`,
   `ds`, `di` and `f`, uses `dsdi` for its own table lookup (`.mv dsdi, :os_metatab`, `cal :poke16`), and pops
   `di`, `ds`, `ci`, `cs` and `a` back before `cal :var_oscall` (line 1341). So a bcOS target starts with the
   caller's `dsdi`. What the caller sees after `os_metacall` returns is whatever the target left in `dsdi`.

## 1. `src/bc/runtime.basm` (module RUNTIME)

| Routine | uses/clobbers `dsdi` | called from B / calls B | I2 needs |
|---|---|---|---|
| `poke16` | yes (`inc dsdi`, line 122) | B: `bc_ast.py` 447, 451 (main entry); also `stackvarset16` and `stackvar8st16` | caller reloads |
| `peek16` | yes (`inc dsdi`, line 133) | B: `bc_ast.py` 592 (`#` dereference), `stackvar8gt16` | caller reloads |
| `printhex4` (os 0x03) | no (bcOS `printhex4`, see table 2) | from asm: `stdioa.basm` | nothing |
| `printhex8` (os 0x04) | no (bcOS, see table 2) | from asm: `stdioa.basm` | nothing |
| `printhex16` (os 0x05) | no (bcOS, see table 2) | from asm: `stdioa.basm` | nothing |
| `print_newline` (os 0x00) | no (bcOS, see table 2) | from asm: `stdioa.basm`; `bc/code/stdio.b` | nothing |
| `printstr` (os 0x02) | yes (bcOS `inc dsdi`, table 2) | from asm: `stdioa.basm` (`F_puts`, `F_putsnl`, `F_printf`) | caller reloads |
| `readstr` (os 0x0d) | no (bcOS saves and restores, table 2) | from asm: `stdioa.basm` (`F_readsn`) | nothing for `readstr` itself; `F_readsn` clobbers through `stackvar8gt*`, so the B caller reloads |
| `nextword` (os 0x12) | yes (bcOS `inc dsdi`, table 2) | from asm: `stringsa.basm` (`F_strnextword`) | caller reloads |
| `nextval8` (os 0x13) | yes (bcOS `inc dsdi`, table 2) | no caller in `src` outside bcOS | caller reloads |
| `upchar` (os 0x11) | no (bcOS, table 2) | from asm: `stringsa.basm` (`F_upchar`); also `parsehex4` | nothing |
| `parsehex4` (os 0x0e) | no (bcOS reads `mov a, #dsdi` only, table 2) | no caller in `src` outside bcOS | nothing |
| `parsehex8` (os 0x0f) | yes (bcOS `inc dsdi` twice, table 2) | no caller in `src` outside bcOS | caller reloads |
| `parsehex16` (os 0x10) | yes (bcOS calls `parsehex8` twice, table 2) | no caller in `src` outside bcOS | caller reloads |
| `str_cpy` (os 0x17) | yes (bcOS `inc dsdi`, table 2) | from asm: `stringsa.basm` (`F_strcpy`) | caller reloads |
| `str_len8` (os 0x18) | no (bcOS saves and restores `di`/`ds`, table 2) | from asm: `stringsa.basm` (`F_strnlen8`) | nothing (the caller's `stackvar*` still clobbers) |
| `gt16` (os 0x21) | no (bcOS reads `sub ds` and `sub di` only, table 2) | B: `bc_ast.py` 755, 761 | nothing |
| `gteq16` (os 0x22) | no (bcOS reads `sub ds` and `sub di` only, table 2) | B: `bc_ast.py` 733, 747 | nothing |
| `eq16` (os 0x23) | no (bcOS reads `sub ds` and `sub di` only, table 2) | B: `bc_ast.py` 722, 740 | nothing |
| `mfill` (os 0x31) | yes (bcOS `inc dsdi`, table 2) | from asm: `stda.basm` (`F_mfill`) | caller reloads |
| `mem_cpy` (os 0x08 then 0x32) | yes (bcOS `mem_xcpy` calls `peek16` and `mem_cpy`, table 2) | from asm: `stda.basm` (`F_memcpy`) | caller reloads |
| `strncpy` (os 0x33) | yes (bcOS `inc dsdi`, table 2) | from asm: `stringsa.basm` (`F_strncpy`) | caller reloads |
| `fatal` (os 0x14) | writes `dsdi` in bcOS, then `kil` (bcOS `fatal`, line 374) | no return | nothing (no return) |
| `stackoffscalc` | yes (`.mv dsdi, :sys_stackhead` line 329; `clr :peek16` line 319) | from `stackvarget*` and `stackheadroll` only | caller reloads |
| `stackoffsclc8` | yes (`.mv dsdi, :sys_stackhead` line 343, `clr :peek16` line 344, end line 358) | from `stackvar8*` and `stackheadrll8` only | caller reloads |
| `stackheadroll` | yes (`clr :poke16`, `.mv dsdi, :sys_stackhead`, lines 370-371) | B: `bc_ast.py` 228, 259 (scope push and pop, large offsets) | caller reloads |
| `stackheadrll8` | yes (`clr :poke16`, `.mv dsdi, :sys_stackhead`, lines 385-386) | B: `bc_ast.py` 220, 251 (scope push and pop) | caller reloads |
| `stackvarget8` | yes (`clr :stackoffscalc`, line 403) | B: `bc_ast.py` 552-563 (name chosen per access) | caller reloads |
| `stackvarget16` | yes (`clr :stackoffscalc` line 420, `clr :peek16` line 423) | B: `bc_ast.py` 552-563 (name chosen per access) | caller reloads |
| `stackvarset8` | yes (`clr :stackoffscalc` line 439) | B: `bc_ast.py` 842-856 (name chosen per access) | caller reloads |
| `stackvarset16` | yes (`clr :stackoffscalc` line 458, `clr :poke16` line 463) | B: `bc_ast.py` 842-856 (name chosen per access) | caller reloads |
| `stackvar8gt8` | yes (`clr :stackoffsclc8`, line 476, ends with `.mv dsdi, :sys_stackhead` via it) | B: `bc_ast.py` 552-554; asm: `bdos/*a.basm` | caller reloads |
| `stackvar8gt16` | yes (`clr :stackoffsclc8` line 491, `clr :peek16` line 494) | B: `bc_ast.py` 552-554; asm: `bdos/*a.basm` | caller reloads |
| `stackvar8st8` | yes (`clr :stackoffsclc8` line 508) | B: `bc_ast.py` 842-844; asm: `bdioa.basm` | caller reloads |
| `stackvar8st16` | yes (`clr :stackoffsclc8` line 525, `clr :poke16` line 530) | B: `bc_ast.py` 842-844; asm: `bdioa.basm`, `stdioa.basm` | caller reloads |
| `mseek` | yes (`.mv dsdi, :sys_seektmp` line 538, `inc dsdi` line 549) | from asm: `stdmema.basm` (`F_mseeknode`) | caller reloads |

Data labels `sys_stdprntf` and `sys_seektmp` are not routines. `runtime_entry` is a fill of `mov a, 0xff`.

## 2. bcOS routines reached through `os_metacall` (`src/bc81asmc/bcOS/bcos.basm`)

The dispatcher `os_call` (line 1320) restores `dsdi` for its target (fact 2). So for these entries the only
question is what the target writes. The table index is from `os_metatab` (line 13).

| Group | Entries (index: routine) | uses/clobbers `dsdi` | called from B / calls B | I2 needs |
|---|---|---|---|---|
| A. no write | 0x00 `print_newline`; 0x03 `printhex4`; 0x04 `printhex8` (`cal :printhex4`, lines 122, 125); 0x05 `printhex16` (`cal :printhex8`, lines 136, 138); 0x11 `upchar`; 0x21-0x23 `gt16`, `gteq16`, `eq16` (`sub ds`, `sub di`, lines 695-699, 713-717, 731-734, read only) | no | via runtime (table 1) | nothing |
| A2. no write (saved) | 0x08 `setvarparam16` (`push di`, `push ds`, `pop`, lines 153-157); 0x0d `readstr` (`push ds`/`push di` at 193-194, `pop` at 235-236); 0x15 `error` (push and pop, lines 381-394); 0x16 `print_format` (push and pop, lines 402, 434-435); 0x18 `str_len8` (push and pop, lines 457, 470-471) | no (the write to `dsdi` is undone by the pops) | via runtime or dynamic | nothing |
| A3. read only | 0x0e `parsehex4` (`mov a, #dsdi`, line 243, no write) | no | via runtime | nothing |
| B. advances `dsdi` | 0x02 `printstr` (`inc dsdi`, line 91); 0x0f `parsehex8` (`inc dsdi`, lines 277, 280); 0x10 `parsehex16` (via `parsehex8`, lines 295-298); 0x12 `nextword` (`inc dsdi`, lines 324, 327); 0x13 `nextval8` (`inc dsdi`, line 345); 0x17 `str_cpy` (`inc dsdi`, line 446); 0x31 `mfill` (`mov #dsdi, a` and `inc dsdi`, lines 753-754); 0x33 `strncpy` (`inc dsdi`, line 837); 0x09 and 0x0a `poke16`, `peek16` (`inc dsdi`, lines 167, 177) | yes | via runtime (table 1) | caller reloads |
| B2. copies, then writes | 0x32 `mem_xcpy` (`cal :peek16`, line 772, then `cal :mem_cpy` at line 781; the `mem_cpy` header says `dsdi` is destroyed) | yes | via runtime `mem_cpy` (table 1) | caller reloads |
| C. no return | 0x14 `fatal` (`kil`, line 374); 0x2d `os_hello_nxt` (`.mv dsdi, :data_free`, line 1412; the block 1412-1541 has no `ret`, and `os_goto_parse` jumps back into the shell loop) | yes, but the routine never returns to its caller | `fatal` from runtime; `os_hello_nxt` from `bdosa.basm` `F_eject` (bdos.b line 301) | nothing (no return) |
| D. dynamic | any index: `bdosha.basm` `F_bdio_call` passes the function number from the program (`BCOSMETA_BDOSCALLNO`), and the slot 0x37 entry is `bdio_call` | depends on the target; not all entries were read for this inventory (for example 0x19-0x2c and 0x2e-0x30) | from B through `F_bdio_call` (bdosh.b) | caller reloads, unconditionally (the target is not known statically) |

Entries 0x34-0x3a are `0x00` in the table (bcos.basm lines 14-17), so a call to them is not a valid call.

## 3. `src/bdos/*a.basm` (bdos modules, one per B library)

The B source column is the `#link` line of the B file (`std.b` links `stda`, and so on). "Caller reloads" means
the B caller reloads the base after the call.

| Module | Routine | uses/clobbers `dsdi` | called from B / calls B | I2 needs |
|---|---|---|---|---|
| bdioa | `F_bdio_getstate` | no (`in`, `mov ci`, `mov cs`) | B: `bdio.b` line 11 | nothing |
| bdioa | `F_bdio_rngbyte` | no (`in`, `mov ci`, `mov cs`) | B: `bdio.b` line 1274 | nothing |
| bdioa | `F_bdio_get_procstackhead` | no (`mov cs, ss`, `mov ci, si`) | B: `bdio.b` line 50 | nothing |
| bdioa | `F_bdio_get_sysstackhead` | yes (`.mv dsdi, :sys_stackhead`, `cal :peek16`) | B: `bdio.b` line 52 | caller reloads |
| bdioa | `F_bdio_fddout` | yes (`cal :stackvar8gt8`, then `mov di, FDD_PORT`) | B: `bdio.b` line 13 | caller reloads |
| bdioa | `F_bdio_run` | yes (`cal :stackvar8gt16`; `cal csci` runs the loaded program) | B: `bdos.b` line 140 | caller reloads |
| bdioa | `F_bdio_install` | yes (`.mv dsdi, :bdio_slotaddr`, `cal :poke16`) | B: `bdos.b` line 174 | caller reloads |
| bdioa | `bdio_call` (bcOS slot 0x37) | reads `dsdi` as its argument (`mov cs, ds`, `mov ci, di`); then `cal :stackvar8st16` writes it | entered by bcOS (not by B); calls B `F_bdio_dispatch` | nothing on the caller side; the B callee sets its own base |
| bdosa | `F_eject` | yes, but the bcOS target (0x2d) never returns | B: `bdos.b` line 301 | nothing (no return) |
| bdosa | `F_bdos_halt` | no (`kil`) | B: `bdos.b` line 298 | nothing (no return) |
| bdosha | `F_bdio_call` | yes (`cal :stackvar8gt8`, `cal :stackvar8gt16`, `pop ds`, `pop di`, then the dynamic `cal :os_metacall`) | B: `bdosh.h` prototype (`bdosh.b` links it) | caller reloads |
| fddtesta | `F_getFddPing` | no (`mov ci`, `out`, `in`) | B: `fddtest.b` | nothing |
| stda | `F_peek8` | yes (`cal :stackvar8gt16`) | B: `std.b` | caller reloads |
| stda | `F_peek16` | yes (`cal :stackvar8gt16`, `cal :peek16`) | B: `std.b` | caller reloads |
| stda | `F_poke8` | yes (`cal :stackvar8gt8`, `cal :stackvar8gt16`) | B: `std.b` | caller reloads |
| stda | `F_poke16` | yes (`cal :stackvar8gt16`, `cal :poke16`) | B: `std.b` | caller reloads |
| stda | `F_mfill` | yes (`cal :stackvar8gt16`, then `cal :mfill`) | B: `std.b` | caller reloads |
| stda | `F_memcpy` | yes (`cal :stackvar8gt16`, then `cal :mem_cpy`) | B: `std.b` | caller reloads |
| stdioa | `F_putdigit`, `F_putb`, `F_putc` | yes (`cal :stackvar8gt8`) | B: `stdio.b` | caller reloads |
| stdioa | `F_putw`, `F_putwnl` | yes (`cal :stackvar8gt16`) | B: `stdio.b` | caller reloads |
| stdioa | `F_putnl` | no (`cal :print_newline` only, which does not write `dsdi`) | B: `stdio.b` | nothing |
| stdioa | `F_puts`, `F_putsnl` | yes (`cal :stackvar8gt16`, `mov ds, cs`, `mov di, ci`, `cal :printstr` advances) | B: `stdio.b` | caller reloads |
| stdioa | `F_readsn` | yes (`cal :stackvar8gt16`, `pop di`, `pop ds`) | B: `stdio.b` | caller reloads |
| stdioa | `F_printf` | yes (`mov di, a`, `cal :stackvar8st16`, `cal :printstr`) | B: `stdio.b` | caller reloads |
| stdmema | `F_mhead` | yes (`.mv dsdi, :sys_heaphead`, `cal :peek16`) | B: `stdmem.b` | caller reloads |
| stdmema | `F_mseeknode` | yes (`cal :stackvar8gt16`, `cal :mseek` writes `dsdi`) | B: `stdmem.b` | caller reloads |
| stdmema | `F_mstackptr` | yes (`mov ds, 0x00`, `mov di, 0x03`) | B: `stdmem.b` | caller reloads |
| stringsa | `F_strpeek8` | yes (`cal :stackvar8gt16`) | B: `strings.b` | caller reloads |
| stringsa | `F_strpoke8` | yes (`cal :stackvar8gt8`, `cal :stackvar8gt16`) | B: `strings.b` | caller reloads |
| stringsa | `F_strnlen8` | yes (`cal :stackvar8gt16`, `pop di`, `pop ds`) | B: `strings.b` | caller reloads |
| stringsa | `F_strcpy` | yes (`cal :stackvar8gt16`, `cal :str_cpy` advances) | B: `strings.b` | caller reloads |
| stringsa | `F_strncpy` | yes (`cal :stackvar8gt8`, `cal :strncpy` advances) | B: `strings.b` | caller reloads |
| stringsa | `F_upchar` | yes (`cal :stackvar8gt8`) | B: `strings.b` | caller reloads |
| stringsa | `F_strnextword` | yes (`mov ds, cs`, `mov di, ci`, `cal :nextword` advances) | B: `strings.b` | caller reloads |

## 4. `src/bcc64/basma.basm` and `src/bcc64/basm2a.basm`

| Module | Routine | uses/clobbers `dsdi` | called from B / calls B | I2 needs |
|---|---|---|---|---|
| basma | `F_basm_scan` | yes (`cal :stackvar8gt16`; the loop uses `inc dsdi` and `mov a, #dsdi`) | B: `basm.b` (links `basma`) | caller reloads |
| basma | `F_basm_strip` | yes (`cal :stackvar8gt16`; `mov ds, cs`, `mov di, ci`, `mov #dsdi, a`) | B: `basm.b` | caller reloads |
| basm2a | `F_basm2_look` | yes (`cal :stackvar8gt16`; `inc dsdi`; `mov ds, 0x00`, `mov di, a`) | B: `basm2.b` (links `basm2a`) | caller reloads |

## Conclusion

- **G16 can stay unchanged.** G16 says the callee may change every register and that the CPU stack is
  balanced on return. It also says the caller moves `sys_stackhead` back. So the frame base is recoverable after
  any call: the caller reloads `dsdi` from `sys_stackhead` (the cost T1 must count). No routine in tables 1 to 4
  needs a change to its contract. A caller reloads only after a routine that writes `dsdi` (most of table 3 and
  table 1), so T1 can count the reloads from these tables instead of assuming one reload per call.
- **Two cases need the reload without a static list:** the dynamic bcOS entries reached through `F_bdio_call`
  (table 2, group D), and `F_bdio_run` (`cal csci` into a loaded program, table 3). For `F_bdio_run`, whether the
  loaded program restores `sys_stackhead` on return is not checked in this inventory.
- **G4 needs an amendment, but only for generated B code.** G4 says `dsdi` is the second operand or address
  register in all generated code and asm modules. With I2, `dsdi` is the base inside a B function, so the operand
  is loaded after the base is saved or reloaded. The asm modules are unchanged: they are called with the operand in
  `dsdi` as before. No new ABI version is needed for that. The G4 text needs the B-code exception.
- **The sentence in G16 about roadmap item 5b** ("inline variable access ... stays compatible") holds for I1, which
  does not reserve `dsdi`. For I2 it holds for the callee contract only, because of the G4 change above.
- **BASM, BASM2 and BLINK are affected as B programs, not through the ABI.** Their B code is generated by `bc`, so
  the I2 code is different (its size is T1's question). Their linked asm modules (`basma.basm`, `basm2a.basm`, and
  `stdioa.basm` through `stdio.b`) need no change. BLINK links `stdio` only (`blink.b`).
- **BOF (G15) is not affected.** I2 adds no record and no fix kind. The base is loaded from `sys_stackhead` with
  `.mv dsdi, :sys_stackhead`, which is the same kind of reference as the one in `stackoffsclc8` today, and BOF already
  has an absolute 16-bit fix for it (`TAG_ABS16 = 0xF1` in `src/bof.py`, line 32). The record layout is unchanged.
