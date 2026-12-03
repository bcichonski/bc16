#!/usr/bin/env python3
"""Code model spike (#17), speed: how many emulator instructions would a cheaper variable access save?

Usage: python3 docs/analysis/07-measurements/codemodel_dyn.py src

Needs a fully built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc), like
codemodel.py, whose prototype access sequences it reuses (imported, its output is not changed). Nothing is written
under src/: discs are copied to a temporary folder, no trace (cpudebug.log) is ever switched on.

1. Instructions per access. The prototype sequences of codemodel.py for T0 (today), R1 (#214), I1 and I2 are
   assembled with bc81asmc and RUN in the emulator (T0 against the real stackvar8* routines of runtime.basm; the R1
   entries are 'mov a, off' + 'jmr cond, :stackvar8*' trampolines, so R1 costs one instruction more than T0 and saves
   bytes only). Every run checks the result (value read, or bytes written at stackhead + off) and counts the executed
   instructions from the first instruction of the sequence to the one after it. Offsets are measured per class
   (0, +1, -1, other +, other -) and extreme offsets are run to check that the class decides. For I2 the per-function
   prologue, the base reload after a call and the dsdi save/restore pair are run the same way.
2. Workloads, run headless in-process on temporary copies of the discs (inputs of the e2e tests): BLINK linking
   HELLO (test_e2e_bcc64_blink), a texted session that types HELLO.BAS (test_e2e_basm_workflow), BASM assembling
   it, and `ls` under bdos (bdos_ls). A workload that needs more than the instruction or wall-clock limit below is
   skipped and reported as such. The emulator loop counts, by PC (symbol addresses from the .map files of the
   built programs): the instructions executed, every entry to a stackvar* routine (kind, offset from register a) and
   the instructions inside it up to its return (stack pointer above the entry value).
3. I2 overhead is counted dynamically with the rules of codemodel.py (i2_extras), applied to the flat listings: each
   charged event is an instruction address inside a function (offset from the function start); the offset is added
   to the function's `F_<name>` address of the linked image, and the emulator counts the executions. 'I2 eager'
   reloads the base after every call, 'I2 lazy' only before the access that follows a clobber (it needs flow
   tracking in the compiler). The static event counts are checked against codemodel.i2_extras.
4. Projection per workload: total instructions today (T0), minus the instructions of all short accesses, plus the
   same accesses under the model (plus the I2 overhead). Long offsets (stackvarget*/set*) stay T0 in every model.

Baseline caveat: today's frame layout. #211/#212 change the offset histogram; they are not re-measured here.
"""
import collections
import contextlib
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import codemodel as cm  # noqa: E402

KINDS = cm.KINDS
MODELS = ('T0', 'R1', 'I1', 'I2')
BENCH_FRAME = 0xC100          # sys_stackhead value of the micro-benchmarks
BENCH_ORG = 0x6000
CLASS_REPS = (0, 1, -1, 5, -5)                  # one offset per class (0, +1, -1, other +, other -)
CHECK_OFFS = (2, 7, 8, 126, -2, -7, -8, -126)   # must cost what their class costs
LONG_SITE_INSTR = 4          # mov ds, mov di, xor a / mov a,1, cal in front of a stackvarget*/set* routine
USER_BASE = 0x6000
MAX_INSTRUCTIONS = 120_000_000  # per workload; beyond it the workload is skipped
MAX_SECONDS = 240               # wall-clock limit per workload
C20_BUDGET = 30_000_000

SV_SHORT = {'stackvar8gt8': 'r8', 'stackvar8gt16': 'r16', 'stackvar8st8': 'w8', 'stackvar8st16': 'w16'}
SV_LONG = {'stackvarget8': 'r8', 'stackvarget16': 'r16', 'stackvarset8': 'w8', 'stackvarset16': 'w16'}
RUNTIME_SECTIONS = ('peek16', 'poke16', 'stackoffsclc8', 'stackvar8gt8', 'stackvar8gt16', 'stackvar8st8',
                    'stackvar8st16')


# --------------------------------------------------------------------------------------------------------
# Emulator
# --------------------------------------------------------------------------------------------------------

def load_emulator(src):
    """The repo's emulator, in-process (the same way the e2e harness boots it)."""
    sys.path.insert(0, src)
    spec = importlib.util.spec_from_file_location('bc64_main', os.path.join(src, 'bc64.py'))
    emu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(emu)
    from bc64 import bc64_env, bc8183_cpu
    return emu, bc64_env, bc8183_cpu


# --------------------------------------------------------------------------------------------------------
# 1. Instructions per access: the prototype sequences, run in the emulator
# --------------------------------------------------------------------------------------------------------

def runtime_text(src, wanted):
    """The sections `wanted` of src/bc/runtime.basm (without their .sect lines)."""
    out = []
    keep = False
    for line in cm.read(os.path.join(src, 'bc', 'runtime.basm')).splitlines():
        m = re.match(r'\.sect (\w+)', line)
        if m:
            keep = m.group(1) in wanted
            continue
        if keep:
            out.append(line)
    return '\n'.join(out)


def bench_cases():
    """[(model, kind, off)] to run: every model and kind at the class representatives and the check offsets."""
    return [(m, k, o) for m in MODELS for k in KINDS for o in CLASS_REPS + CHECK_OFFS
            if not (m == 'R1' and abs(o) > cm.R1_MAX)]  # R1 has no entry there: it is T0


def assemble_bench(src, asmc, work):  # src is absolute
    """Assemble all benchmark sequences into one image; returns (bytes, {label: address}, {case: index})."""
    cases = bench_cases()
    seqs = {c: cm.sequence(*c) for c in cases}
    extra = {'i2_prologue': cm.I2_PROLOGUE, 'i2_reload': cm.I2_RELOAD,
             'i2_save_restore': cm.I2_SAVE + cm.I2_RESTORE}
    lines = ['.org 0x%04x' % BENCH_ORG]
    names = {}
    for i, c in enumerate(cases):
        names[c] = i
        lines.append('C%d:' % i)
        lines.extend('    ' + ins for ins in seqs[c])
        lines.append('E%d: nop' % i)
    for name, seq in extra.items():
        lines.append('X_%s:' % name)
        lines.extend('    ' + ins for ins in seq)
        lines.append('XE_%s: nop' % name)
    lines.append('    kil')
    entries = set()
    for seq in seqs.values():
        for ins in seq:
            m = re.match(r'cal :(sv_\w+)', ins)
            if m:
                entries.add(m.group(1))
    # R1 entries sit right before the routine they enter (jmr reaches 127 bytes): the offset built in, then jmr
    for r in ('peek16', 'poke16', 'stackoffsclc8', 'stackvar8gt8', 'stackvar8gt16', 'stackvar8st8', 'stackvar8st16'):
        for e in sorted(entries):
            m = re.match(r'sv_(gt8|gt16|st8|st16)_(m?)(\d+)$', e)
            if 'stackvar8' + m.group(1) != r:
                continue
            a = int(m.group(3)) | (0x80 if m.group(2) else 0)
            lines.append('%s: mov a, 0x%02x' % (e, a))
            lines.append('    jmr %s, :%s' % ('z' if a == 0 else 'nz', r))  # mov sets the flags
        lines.append(runtime_text(src, (r,)))
    lines.append('sys_stackhead: .db 0x%02x, 0x%02x' % (BENCH_FRAME >> 8, BENCH_FRAME & 0xff))
    with open(os.path.join(work, 'bench.basm'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    cm.run([sys.executable, asmc, 'bench.basm', '--map', 'bench.map'], work)
    labels = {}
    for line in cm.read(os.path.join(work, 'bench.map')).splitlines():
        m = re.match(r'0x([0-9a-f]+) label (\w+)$', line)
        if m:
            labels[m.group(2)] = int(m.group(1), 16)
    # the assembler writes a tape (.btap); ftool btap2bin turns it into the bytes from the org on
    cm.run([sys.executable, os.path.join(src, 'ftool.py'), 'btap2bin', 'bench.btap', 'bench.bin'], work)
    with open(os.path.join(work, 'bench.bin'), 'rb') as f:
        return f.read(), labels, names


class Bench:
    """Runs the assembled sequences in a bare emulator (no ROM, no discs)."""

    def __init__(self, emu, bc64_env, cpu_mod, image, labels, names):
        env = bc64_env.ScriptedEnvironment(debug=False)
        self.computer = emu.Bc64(env, False, True)
        self.computer.write_top_kil()
        self.cpu_mod = cpu_mod
        self.labels = labels
        self.names = names
        for i, b in enumerate(image):
            self.computer.mem.write_byte(BENCH_ORG + i, b)

    def reg(self, name):
        return self.computer.cpu.regs[getattr(self.cpu_mod.Bc8183, name)]

    def run_to(self, start, end, setup):
        cpu, mem = self.computer.cpu, self.computer.mem
        for o in range(-140, 142):  # known bytes around the frame
            mem.write_byte(BENCH_FRAME + o, (o * 7 + 3) & 0xff)
        for name in ('A', 'F', 'CS', 'CI', 'DS', 'DI'):
            self.reg(name).set(0)
        setup()
        cpu.pc.set(start)
        cpu.inc_pc(0)
        n = 0
        while cpu.pc.get() != end:
            cpu.run_next_opcode()
            n += 1
            if n > 5000:
                sys.exit('benchmark sequence did not finish')
        return n

    def access(self, model, kind, off):
        """Executed instructions of one access; checks the result."""
        i = self.names[(model, kind, off)]
        mem = self.computer.mem
        base = BENCH_FRAME

        def setup():
            if model == 'I2':  # dsdi holds the frame base
                self.reg('DS').set(base >> 8)
                self.reg('DI').set(base & 0xff)
            if kind in ('w8', 'w16'):
                self.reg('CS').set(0xAB)
                self.reg('CI').set(0xCD)

        n = self.run_to(self.labels['C%d' % i], self.labels['E%d' % i], setup)
        addr = base + off
        cs, ci = self.reg('CS').get(), self.reg('CI').get()
        if kind == 'r8':
            assert (cs, ci) == (0, mem.read_byte(addr)), 'wrong value read: %s %s %d' % (model, kind, off)
        elif kind == 'r16':
            assert (cs, ci) == (mem.read_byte(addr), mem.read_byte(addr + 1)), \
                'wrong value read: %s %s %d' % (model, kind, off)
        elif kind == 'w8':
            assert mem.read_byte(addr) == 0xCD, 'wrong byte written: %s %s %d' % (model, kind, off)
        else:
            assert (mem.read_byte(addr), mem.read_byte(addr + 1)) == (0xAB, 0xCD), \
                'wrong bytes written: %s %s %d' % (model, kind, off)
        if model == 'I2':
            assert (self.reg('DS').get() << 8) | self.reg('DI').get() == base, 'I2 lost the base: %s %d' % (kind, off)
        return n

    def snippet(self, name):
        """Executed instructions of the I2 prologue, reload or save/restore pair (checks the base)."""
        n = self.run_to(self.labels['X_' + name], self.labels['XE_' + name],
                        lambda: (self.reg('DS').set(0x12), self.reg('DI').set(0x34)))
        if name == 'i2_save_restore':
            assert (self.reg('DS').get(), self.reg('DI').get()) == (0x12, 0x34), 'save/restore lost dsdi'
        else:
            assert (self.reg('DS').get() << 8) | self.reg('DI').get() == BENCH_FRAME, name + ' did not load the base'
        return n


def off_rep(off):
    """The measured class representative of an offset."""
    if off in (0, 1, -1):
        return off
    return 5 if off > 1 else -5


class Costs:
    """Instructions per access, measured; a lookup falls back to the class representative."""

    def __init__(self, bench):
        self.t = {c: bench.access(*c) for c in bench_cases()}
        for m in MODELS:
            for k in KINDS:
                for o in CHECK_OFFS:
                    if m == 'R1' and abs(o) > cm.R1_MAX:
                        continue
                    if self.t[(m, k, o)] != self.t[(m, k, off_rep(o))]:
                        sys.exit('instruction count differs inside its offset class: %s %s %d' % (m, k, o))
        self.i2 = {n: bench.snippet(n) for n in ('i2_prologue', 'i2_reload', 'i2_save_restore')}

    def get(self, model, kind, off):
        if model == 'R1' and abs(off) > cm.R1_MAX:
            model = 'T0'
        return self.t[(model, kind, off_rep(off))]


# --------------------------------------------------------------------------------------------------------
# 3. I2 events from the flat listings: addresses relative to the function start
# --------------------------------------------------------------------------------------------------------

def listing_functions(path):
    """[(function, events)] like codemodel.parse_listing, with the address and first byte of each instruction."""
    out = []
    fname, events = None, []
    for line in cm.read(path).splitlines():
        m = re.match(r'\s*;FUNCTION (\w+)', line)
        if m:
            out.append((fname, events))
            fname, events = m.group(1), []
            continue
        if re.match(r'\s*;END OF FUNCTION', line):
            out.append((fname, events))
            fname, events = None, []
            continue
        m = cm.LINE.match(line)
        if m:
            byts = m.group(2).split()
            text = m.group(3).split(';')[0].strip()
            if text:
                events.append(['ins', len(byts), text, int(m.group(1), 16), byts[0]])
            elif events and events[-1][0] == 'ins':
                events[-1][1] += len(byts)
            continue
        if cm.LABEL.match(line):
            events.append(['label', int(line.split()[0], 16)])
    out.append((fname, events))
    return out


def group_addr(events):
    """codemodel.group with the address of the access (its `mov a`) or of the long call kept:
    ['acc', kind, nbytes, addr, first byte] and ['long', kind, nbytes, addr, first byte]."""
    res = []
    for ev in events:
        if ev[0] == 'ins':
            m = re.match(r'cal :stackvar8(gt8|gt16|st8|st16)$', ev[2])
            if m and res and res[-1][0] == 'ins' and re.match(r'mov a, 0x([0-9a-f]{2})$', res[-1][2]):
                res[-1] = ['acc', cm.ROUTINE_KIND[m.group(1)], res[-1][1] + ev[1], res[-1][3], res[-1][4]]
                continue
            m = re.match(r'cal :stackvar(get8|get16|set8|set16)$', ev[2])
            if m:
                while res and res[-1][0] == 'ins' and re.match(r'(mov ds, 0x|mov di, 0x|xor a$|mov a, 0x01$)',
                                                                res[-1][2]):
                    res.pop()
                res.append(['long', cm.LONG_ROUTINE_KIND[m.group(1)], ev[1], ev[3], ev[4]])
                continue
        res.append(ev)
    return res


def i2_events(path):
    """{function: [(rel offset, first byte, tag)]}: the events of codemodel.i2_extras (same rules) as addresses.
    Tags: pro / rel / sr (eager: prologue, reload after a call, save+restore pair), lz1 / lzr (lazy: first load,
    reload before an access that follows a clobber)."""
    result = {}
    for fname, events in listing_functions(path):
        if fname is None:
            continue
        events = group_addr(events)
        if not any(e[0] == 'acc' for e in events):
            continue
        first = next(e for e in events if e[0] in ('label', 'ins'))
        start = first[1] if first[0] == 'label' else first[3]
        found = []
        by_addr = {e[3]: e[4] for e in events if e[0] == 'ins'}
        last_addr = max(by_addr, default=start)

        def add(addr, tag):
            found.append((addr - start, by_addr.get(addr), tag))

        for e in events:
            if e[0] == 'acc':
                by_addr[e[3]] = e[4]
        add(start, 'pro')
        run_open, dirty, first_lazy = False, True, True
        for ev in events:
            kind = ev[0]
            if kind == 'ins':
                text = ev[2]
                if cm.is_call(text):
                    add(ev[3], 'rel')
                    run_open, dirty = False, True
                elif cm.uses_dsdi(text):
                    run_open, dirty = True, True
                elif cm.is_flow(text) and run_open:
                    add(ev[3], 'sr')
                    run_open = False
            elif kind == 'long':
                add(ev[3], 'rel')
                run_open, dirty = False, True
            elif kind == 'label':
                dirty = True
            elif kind == 'acc':
                if run_open:
                    add(ev[3], 'sr')
                    run_open = False
                if dirty:
                    add(ev[3], 'lz1' if first_lazy else 'lzr')
                    first_lazy, dirty = False, False
        if run_open:
            add(last_addr, 'sr')
        result[fname] = found
    return result


STATIC_TAG = {'pro': ('eager', 'prologue'), 'rel': ('eager', 'reload'), 'sr': ('eager', 'saverestore'),
              'lz1': ('lazy', 'prologue'), 'lzr': ('lazy', 'reload')}


def check_events_static(sizes, lst, events):
    """My event counts must equal codemodel.i2_extras for the same listing."""
    want = cm.i2_extras(sizes, cm.parse_listing(lst))
    have = collections.Counter()
    for found in events.values():
        for _, _, tag in found:
            have[STATIC_TAG[tag]] += 1
    for (model, what), n in have.items():
        if want[model][what][0] != n:
            sys.exit('%s: %s %s events %d differ from codemodel.i2_extras %d' % (lst, model, what, n,
                                                                                want[model][what][0]))


# --------------------------------------------------------------------------------------------------------
# Programs: images, maps, watched addresses
# --------------------------------------------------------------------------------------------------------

def read_map(path):
    labels, org = {}, None
    for line in cm.read(path).splitlines():
        m = re.match(r'; org 0x([0-9a-f]+)', line)
        if m:
            org = int(m.group(1), 16)
        m = re.match(r'0x([0-9a-f]+) label (\w+)$', line)
        if m:
            labels[m.group(2)] = int(m.group(1), 16)
    return org, labels


class Program:
    """A built program image: map, I2 events and stackvar entry addresses as watched PCs."""

    def __init__(self, name, prg, map_, lst, sizes):
        self.name = name
        self.org, self.labels = read_map(map_)
        with open(prg, 'rb') as f:
            self.image = f.read()
        self.events = i2_events(lst)
        check_events_static(sizes, lst, self.events)
        self.tags = {}   # address -> [('ev', tag) | ('sv', kind, is_long)]
        self.missing = []
        self.mismatch = 0
        for lab, kind in SV_SHORT.items():
            if lab in self.labels:
                self.tags.setdefault(self.labels[lab], []).append(('sv', kind, False))
        for lab, kind in SV_LONG.items():
            if lab in self.labels:
                self.tags.setdefault(self.labels[lab], []).append(('sv', kind, True))
        self.event_addrs = {}
        for fname, found in self.events.items():
            base = self.labels.get('F_' + fname)
            if base is None:
                self.missing.append(fname)
                continue
            for rel, fb, tag in found:
                addr = base + rel
                at = addr - self.org
                if fb is not None and (at < 0 or at >= len(self.image) or self.image[at] != int(fb, 16)):
                    self.mismatch += 1
                self.event_addrs[addr] = fb
                self.tags.setdefault(addr, []).append(('ev', tag))

    def memory_mismatch(self, mem):
        """Event/entry addresses whose byte in emulator memory differs from the built image (0 = loaded as built)."""
        bad = 0
        for addr in self.tags:
            at = addr - self.org
            if 0 <= at < len(self.image) and mem[addr] != self.image[at]:
                bad += 1
        return bad


# --------------------------------------------------------------------------------------------------------
# 2. Workloads
# --------------------------------------------------------------------------------------------------------

class Stats:
    def __init__(self):
        self.total = 0
        self.acc = collections.Counter()      # (kind, off or 'long') -> entries
        self.inside = collections.Counter()   # (kind, off or 'long') -> instructions inside the routine
        self.events = collections.Counter()
        self.seconds = 0.0
        self.skipped = None
        self.loaded_ok = None
        self.output = b''


class Skip(Exception):
    pass


def run_workload(emu, bc64_env, cpu_mod, src, discs, keys, bdos, user):
    """Run a session on temp discs {'a','b'} (modified in place); return Stats."""
    cls = cpu_mod.Bc8183
    stats = Stats()
    with tempfile.TemporaryDirectory() as tmp:
        keyfile, out = os.path.join(tmp, 'keys.txt'), os.path.join(tmp, 'out.txt')
        with open(keyfile, 'wb') as f:
            f.write(keys)
        env = bc64_env.ScriptedEnvironment(debug=False, disk_a=discs['a'], disk_b=discs['b'], input_source=keyfile,
                                           output_path=out, tape_dir=tmp)
        computer = emu.Bc64(env, False, False)
        emu.import_rom(os.path.join(src, 'bc81asmc', 'bcOS', 'bcos_v1_2_0.b81'), env, computer.mem)
        computer.write_top_kil()
        cpu, mem = computer.cpu, computer.mem
        cpu.print_context = lambda: None
        pc, si, ss, areg = cpu.pc, cpu.si, cpu.ss, cpu.regs[cls.A]
        watch = {}
        for prog in (bdos, user):
            for addr, tags in prog.tags.items():
                watch.setdefault(addr, []).extend(tags)
        ev, acc, inside = stats.events, stats.acc, stats.inside
        n = 0
        active = None
        entry_sp = in_n = 0
        t0 = time.time()
        cpu.inc_pc(0)
        try:
            while not cpu.kill:
                p = pc.val
                tags = watch.get(p)
                if tags is not None:
                    for tag in tags:
                        if tag[0] == 'ev':
                            ev[tag[1]] += 1
                        else:
                            if tag[2]:
                                key = (tag[1], 'long')
                            else:
                                a = areg.val
                                key = (tag[1], -(a & 0x7f) if a & 0x80 else a)
                            acc[key] += 1
                            active, entry_sp, in_n = key, (ss.val << 8) | si.val, 0
                if p == USER_BASE and stats.loaded_ok is None:
                    stats.loaded_ok = user.memory_mismatch(mem.mem) == 0 and bdos.memory_mismatch(mem.mem) == 0
                cpu.run_next_opcode()
                n += 1
                if active is not None:
                    in_n += 1
                    if ((ss.val << 8) | si.val) > entry_sp:
                        inside[active] += in_n
                        active = None
                if not n & 0xfffff and (n > MAX_INSTRUCTIONS or time.time() - t0 > MAX_SECONDS):
                    raise Skip('over %d M instructions or %d s' % (MAX_INSTRUCTIONS // 1000000, MAX_SECONDS))
        except bc64_env.EndOfInput:
            pass
        except Skip as e:
            stats.skipped = str(e)
        finally:
            env.close()
        stats.total = n
        stats.seconds = time.time() - t0
        if os.path.exists(out):
            with open(out, 'rb') as f:
                stats.output = f.read()
    return stats


# --------------------------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------------------------

def fmt(n):
    return format(n, ',')


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def access_instr(costs, stats, model):
    """Instructions of all accesses of the workload under a model (long accesses unchanged)."""
    total = 0
    for (kind, off), n in stats.acc.items():
        if off == 'long':
            total += stats.inside[(kind, off)] + n * (LONG_SITE_INSTR)
        else:
            total += n * costs.get(model, kind, off)
    return total


def i2_extra(costs, stats, which):
    e, c = stats.events, costs.i2
    if which == 'eager':
        return e['pro'] * c['i2_prologue'] + e['rel'] * c['i2_reload'] + e['sr'] * c['i2_save_restore']
    return e['lz1'] * c['i2_prologue'] + e['lzr'] * c['i2_reload']


def print_costs(costs):
    print('## Instructions per access (measured by running the prototype sequences)')
    print()
    print('Executed instructions from the first instruction of the sequence to the one after it, results checked. '
          'T0 includes the `mov a, off`, the `cal` and the body of the real `stackvar8*` routine. R1 is the '
          'trampoline entry (`mov a, off` + `jmr cond, :stackvar8*`): it saves bytes, not instructions. I1 reloads the '
          'base from sys_stackhead at every access; I2 keeps it in dsdi (writes save and restore dsdi).')
    print()
    cols = [(0, 'off 0'), (1, 'off +1'), (-1, 'off -1'), (5, 'off +n'), (-5, 'off -n')]
    print('| model | kind | ' + ' | '.join(c[1] for c in cols) + ' |')
    print('| :--- | :--- |' + ' ---: |' * len(cols))
    for m in MODELS:
        for k in KINDS:
            print('| %s | %s | ' % (m, cm.KIND_NAME[k]) + ' | '.join(str(costs.t[(m, k, o)]) for o, _ in cols) + ' |')
    print()
    i2 = costs.i2
    print('I2 overhead per event: function prologue %d instr, base reload after a call %d instr, dsdi save/restore '
          'pair %d instr (as codemodel.py defines them). R1 for |off| > %d, and all long offsets, stay T0.'
          % (i2['i2_prologue'], i2['i2_reload'], i2['i2_save_restore'], cm.R1_MAX))
    print()


def print_workload(costs, desc, stats):
    print('### %s' % desc)
    print()
    if stats.skipped:
        print('SKIPPED: %s (%.0f s spent). No numbers for this workload.' % (stats.skipped, stats.seconds))
        print()
        return
    print('Total executed instructions: **%s** (%.0f s of emulator time). Memory matches the built images: %s.'
          % (fmt(stats.total), stats.seconds, 'yes' if stats.loaded_ok else 'NO'))
    print()
    print('Executed `stackvar*` calls by kind and offset class (instructions inside the routines today, T0, '
          'up to and including the return):')
    print()
    cols = [('short +', lambda o: o != 'long' and o >= 0), ('short -', lambda o: o != 'long' and o < 0),
            ('long', lambda o: o == 'long')]
    print('| kind | ' + ' | '.join(c[0] for c in cols) + ' | all calls | instr inside | per call |')
    print('| :--- |' + ' ---: |' * (len(cols) + 3))
    tot_n = tot_i = 0
    for k in KINDS:
        cells, n_all = [], 0
        for _, sel in cols:
            n = sum(c for (kk, o), c in stats.acc.items() if kk == k and sel(o))
            cells.append(fmt(n))
            n_all += n
        i_all = sum(c for (kk, o), c in stats.inside.items() if kk == k)
        tot_n += n_all
        tot_i += i_all
        print('| %s | %s | %s | %s | %.1f |' % (cm.KIND_NAME[k], ' | '.join(cells), fmt(n_all), fmt(i_all),
                                               i_all / n_all if n_all else 0))
    print('| all | %s | %s | %s | %.1f |' % (' | '.join(
        fmt(sum(c for (_, o), c in stats.acc.items() if sel(o))) for _, sel in cols), fmt(tot_n), fmt(tot_i),
        tot_i / tot_n if tot_n else 0))
    print()
    # the dynamic in-call count must equal the prototype's T0 count minus `mov a` and `cal`
    bad = [(k, o) for (k, o), n in stats.acc.items()
           if o != 'long' and stats.inside[(k, o)] != n * (costs.get('T0', k, o) - 2)]
    print('Check: instructions inside the routines equal the prototype T0 count minus 2 (`mov a`, `cal`) for every '
          'executed kind and offset: %s.' % ('yes' if not bad else 'NO for %s' % bad[:5]))
    print()
    today = access_instr(costs, stats, 'T0')
    rows = [('today (T0)', today), ('R1 (#214)', access_instr(costs, stats, 'R1')),
            ('I1 (base from sys_stackhead)', access_instr(costs, stats, 'I1')),
            ('I2 eager (base in dsdi, reload after every call)',
             access_instr(costs, stats, 'I2') + i2_extra(costs, stats, 'eager')),
            ('I2 lazy (reload before the next access)',
             access_instr(costs, stats, 'I2') + i2_extra(costs, stats, 'lazy'))]
    print('Variable access today (`mov a, off` + `cal` + routine): %s instructions = **%.1f %%** of all instructions.'
          % (fmt(today), pct(today, stats.total)))
    print()
    print('| model | access instr | total instr | delta | delta % |')
    print('| :--- | ---: | ---: | ---: | ---: |')
    for name, acc_i in rows:
        total = stats.total - today + acc_i
        print('| %s | %s | %s | %s | %+.1f %% |' % (name, fmt(acc_i), fmt(total), format(total - stats.total, '+,'),
                                                  pct(total - stats.total, stats.total)))
    print()
    e = stats.events
    print('I2 events executed: %s prologues, %s base reloads (eager), %s save/restore pairs (eager); lazy: %s first '
          'loads, %s reloads.' % (fmt(e['pro']), fmt(e['rel']), fmt(e['sr']), fmt(e['lz1']), fmt(e['lzr'])))
    print()


# --------------------------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------------------------

def main():
    if len(sys.argv) != 2:
        sys.exit('usage: codemodel_dyn.py SRC_FOLDER')
    src = os.path.abspath(sys.argv[1])
    emu, bc64_env, cpu_mod = load_emulator(src)
    sys.path.insert(0, os.path.join(src, 'tests'))
    import e2e_harness as h
    import test_e2e_basm_workflow as wf
    import test_e2e_bcc64_blink as blink_t

    with tempfile.TemporaryDirectory() as work:
        asmc = cm.build(src, work)
        # the flat build of `ls` (cm.build builds the programs of codemodel.PROGRAMS)
        cm.run([sys.executable, os.path.join(src, 'bc', 'bc.py'), 'ls.b'], work)
        cm.run([sys.executable, asmc, 'ls.basm', '--lst', 'ls.lst'], work)
        sizes = cm.assemble_prototypes(asmc, work)
        image, labels, names = assemble_bench(src, asmc, work)
        costs = Costs(Bench(emu, bc64_env, cpu_mod, image, labels, names))

        def program(name, prg, map_):
            return Program(name, os.path.join(src, prg), os.path.join(src, map_), os.path.join(work, name + '.lst'),
                           sizes)

        bdos = program('bdos', 'bdos/bdos.prg', 'bdos/bdos.map')
        users = {'blink': program('blink', 'build/asm/blink.prg', 'build/asm/blink.map'),
                 'texted': program('texted', 'bdos/texted.prg', 'bdos/texted.map'),
                 'basm': program('basm', 'build/asm/basm.prg', 'build/asm/basm.map'),
                 'ls': program('ls', 'bdos/ls.prg', 'bdos/ls.map')}

        results = []
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            def disc(name, source):
                path = os.path.join(tmp, name)
                shutil.copyfile(source, path)
                return path

            def run(user, discs, keys):
                return run_workload(emu, bc64_env, cpu_mod, src, discs, keys, bdos, users[user])

            # BLINK linking HELLO (test_e2e_bcc64_blink): A = bcc.bdd, B = work.bdd + HELLO.O
            obj, _ = blink_t.build_hello(tmp)
            work_b = blink_t.work_disc(tmp, {'HELLO.O': obj})
            results.append(('BLINK linking HELLO (`b:`, `blink hello`)',
                            run('blink', {'a': disc('bcc_a.bdd', blink_t.BCC_DISK), 'b': work_b},
                                b'b:\nblink hello\nexit\n')))
            # texted session typing HELLO.BAS (test_e2e_basm_workflow), then BASM on it
            work_t = disc('utils_b.bdd', h.UTILS_DISK)
            keys = b'b:\ntexted\ni 10 10\n' + b''.join(l + b'\n' for l in wf.HELLO_LINES) + b'\ns hello.bas\nq\nexit\n'
            texted = run('texted', {'a': disc('os_a.bdd', h.OS_DISK), 'b': work_t}, keys)
            results.append(('texted session: type %d lines, save HELLO.BAS, quit' % len(wf.HELLO_LINES), texted))
            results.append(('BASM assembling HELLO.BAS (`b:`, `basm hello`)',
                            run('basm', {'a': disc('basm_a.bdd', wf.ASM_DISK), 'b': work_t},
                                b'b:\nbasm hello\nexit\n')))
            # ls under bdos (bdos_ls.in)
            blank = os.path.join(tmp, 'blank_b.bdd')
            h.write_blank_disc(blank)
            results.append(('`ls` under bdos (boot, `ls`, `exit`)',
                            run('ls', {'a': disc('os_ls.bdd', h.OS_DISK), 'b': blank}, b'ls\nexit\n')))

    print("# Code model (#17): speed, emulator instructions on today's frame layout")
    print()
    print('Note: C20 budget for context: helloworld <= %d M instructions across BCC/BCC2/BCC3. The workloads below '
          'are other (smaller) runs; they give the share of variable access and the deltas per model, not a '
          'figure against that budget.' % (C20_BUDGET // 1000000))
    print()
    print_costs(costs)
    print('## Workloads')
    print()
    if b'lines saved' not in texted.output:
        print('WARNING: the texted session did not report "lines saved"; BASM may have run on a missing file.')
        print()
    for desc, stats in results:
        print_workload(costs, desc, stats)
    for name, prog in [('bdos', bdos)] + sorted(users.items()):
        extra = ''
        if prog.missing:
            extra = ', %d functions without an F_ label in the map (%s)' % (len(prog.missing),
                                                                           ', '.join(prog.missing[:4]))
        print('Event table %s: %d watched addresses, %d first-byte mismatches against the listing%s.'
              % (name, len(prog.tags), prog.mismatch, extra))
    print()
    skipped = [d for d, s in results if s.skipped]
    print('Workloads skipped: %s.' % ('; '.join(skipped) if skipped else 'none'))


if __name__ == '__main__':
    main()
