#!/usr/bin/env python3
"""Compare emulator behaviour by diffing two reports made with the same options.

Run this script twice with --root pointing at each checkout. Use identical built
guest files for sessions, or --no-sessions for CPU programs alone. Replay a
differing line with --steps NUMBER and the same --seed (no other programs run).
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from hashlib import sha256
import io
import multiprocessing
from pathlib import Path
import random
import runpy
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DISCS = ('os.bdd', 'utils.bdd', 'bcc.bdd', 'work.bdd')
MACHINE = 'bc128'  # the sessions boot the built discs, which need it (#307)
SIZES = (0x10000, 0x400)
BUDGET = 96

# Raw prefixes exercise interactions unlikely in independent forms.
# Each is followed by the same kind of random stream as an ordinary program.
SELF_MODIFY = '18 00 14 08 11 f0 48 10 5d f0'  # store KIL over the prefetched inc
CALL = 'a8 00 04 f0 81 91 b0'  # call, push, pop, return
PREFIXES = (
    '11 00 1b 00 70 03 5d f0',  # set Z, write F, jmr z past inc
    SELF_MODIFY,
    'c0 11 14 01 d8 41 c0 10',  # mapped read/write, then NeedInput
    'c0 16',  # unmapped port, also a foreign register number
    '11 01 60 02 5d f0',  # not-taken jump via a foreign index
    '21 f0 8f 9b 70 03 5d f0',  # PC data and pop F
    '1f 03 00 00 5d f0',  # PC destination
    CALL,
    '58 18',  # unknown ALU operation
    'e8 61',  # rejected block operand
    'c8 1f',  # port in PC
    '14 ff c8 14',  # out-of-range port
    'c0 20',  # foreign destination before NeedInput
    '10 00',  # missing register
    '31 a0',  # missing pair
    '48 f0',  # store PC
    '8f',  # push PC
    '11 00 60 0f',  # taken jump via a missing pair
    '5f a3 f0 00 00',  # division by zero with a missing pair
    '5f a0 f0 00 01',  # addition with a missing pair
    'a0 f0',  # call frame before TypeError
    'e3 ff ff',  # rejected frame operand
) + tuple('16 00 12 03 18 01 19 02 ' + op + ' 60 f0' for op in ('e8', 'e9', 'ea'))


@dataclass
class Program:
    number: int
    cpu: str
    size: int
    pc: int
    code: bytes
    registers: dict
    flags: int
    slices: list
    trace: bool


def encode(form, rng, wild=False):
    """Fill a layout, normally using common legal operands. Wild fields can
    select any nibble, including holes, PC, foreign registers and bad pairs.
    """
    import bc818x_isa as isa

    fields = [rng.randrange(16) for _ in form.nibbles]
    if not wild:
        pair = rng.choice((isa.REG_CS, isa.REG_DS))
        operands = dict(p=pair, q=isa.ALU16_IMPLIED_PAIR[pair], w=isa.PAIR_LOW_REGISTER[pair],
                        u=rng.choice((isa.REG_A, isa.REG_CI, isa.REG_DI)))
        for i, field in enumerate(form.nibbles):
            if field in 'rs':
                fields[i] = rng.choice((isa.REG_A, isa.REG_CI, isa.REG_DI, isa.REG_CS, isa.REG_DS))
            elif field in operands:
                fields[i] = operands[field]
    for i, mask, value in form.fixed:
        fields[i] = (fields[i] & ~mask) | value
    return bytes(a << 4 | b for a, b in zip(fields[::2], fields[1::2]))


def generate(seed, number):
    import bc818x_isa as isa

    rng = random.Random(f'{seed}/{number}')
    index, variant = divmod(number, len(isa.CPU_NAMES) * len(SIZES))
    cpu = isa.CPU_NAMES[variant % len(isa.CPU_NAMES)]
    size = SIZES[variant // len(isa.CPU_NAMES)]
    forms = [f for f in isa.FORMS if f.cpu in isa.cpu_features(cpu)]
    # Cycle the first instruction so that early stops cannot hide a whole form.
    cycle, slot = divmod(index, len(PREFIXES) + len(forms) + 1)
    if slot < len(PREFIXES):
        code = bytes.fromhex(PREFIXES[slot])
        # The store onto the next opcode and the call use absolute addresses.
        pc = 0 if PREFIXES[slot] in (SELF_MODIFY, CALL) or cycle == 0 else rng.randrange(size - 128)
    else:
        slot -= len(PREFIXES)
        code = (encode(forms[slot], rng, wild=cycle % 3 == 1)
                if slot < len(forms) else rng.randbytes(32))
        # First pass fits the whole instruction. Later passes can wrap or fault.
        pc = 0 if cycle == 0 else rng.choice((0, rng.randrange(size - 128), size - rng.randint(1, 4)))
    if cycle % 4 == 2:
        # Long straight-line runs carry flag changes across many slice boundaries.
        linear = [f for f in forms if f.opcode in (isa.OP_MOV_IMM, isa.OP_MOV_REG, isa.OP_CLC)]
        code += b''.join(encode(rng.choice(linear), rng) for _ in range(64))
    else:
        code += b''.join(encode(rng.choice(forms), rng, wild=rng.randrange(4) == 0)
                         for _ in range(16))
    code += rng.randbytes(32)
    registers = {n: rng.randrange(256) for n in isa.registers_of(cpu).values()}
    if rng.randrange(2):
        registers[isa.REG_SS] = (size - 1) >> 8
        registers[isa.REG_SI] = 0xfe
    registers[isa.REG_PC] = pc
    slices = []
    remaining = BUDGET
    while remaining:
        length = min(remaining, rng.randint(1, 13))
        slices.append(length)
        remaining -= length
    return Program(number, cpu, size, pc, code, registers, rng.randrange(256), slices,
                   rng.randrange(12) == 0)


class Device:
    def __init__(self, port, cpu, events):
        self.io_port = port
        self.cpu = cpu
        self.events = events

    def read_byte(self):
        from bc64.bc64_web import NeedInput
        self.events.append(('in', self.cpu.pc.get(), self.io_port))
        if self.io_port == 0:
            raise NeedInput()
        return 0xa5

    def write_byte(self, value):
        self.events.append(('out', self.cpu.pc.get(), self.io_port, value))


def machine(program, events):
    from bc64.bc64_machine import Bc64
    from bc64.bc64_io import IOBus
    from bc64.bc64_mem import MemBus
    try:
        from bc64.bc818x_cpu import Bc818x
    except ModuleNotFoundError:     # a tree from before the rename in #303
        from bc64.bc8183_cpu import Bc8183 as Bc818x

    # Wire just the CPU and buses for Bc64.run, including nonstandard RAM sizes.
    m = Bc64.__new__(Bc64)
    m.mem = MemBus(None, program.size)
    m.io = IOBus()
    m.cpu = Bc818x(m.mem, m.io, program.trace, cpu=program.cpu)
    for port in (0, 1, 15):
        m.io.add_device(Device(port, m.cpu, events))
    for offset, byte in enumerate(program.code):
        address = (program.pc + offset) & 0xffff
        if address < program.size:
            m.mem.write_byte(address, byte)
    for bit in range(8):
        m.cpu.f.set_flag(bit, program.flags >> bit & 1)
    for n, value in program.registers.items():
        m.cpu.regs[n].set(value)
    m.cpu.filelog = lambda lines: events.append(('trace', tuple(lines)))
    return m


def state(cpu):
    return (tuple((n, cpu.regs[n].get()) for n in sorted(cpu.regs)),
            tuple(cpu.f.flags[n].get() for n in range(8)), cpu.nextbyte, cpu.kill)


def execute(m, slices, events):
    """Keep the limited loop uninstrumented so it can take the fast path."""
    from bc64.bc64_web import NeedInput
    from bc64.bc64_env import EndOfInput

    cpu = m.cpu
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            if slices is None:
                cpu.inc_pc(0)
                for step in range(BUDGET):
                    try:
                        cpu.run_next_opcode()
                    finally:
                        events.append(('step', step + 1, state(cpu)))
                    if cpu.kill:
                        break
            else:
                for limit in slices:
                    try:
                        halted = m.run(limit)
                    finally:
                        events.append(('slice', limit, m.instructions_executed, state(cpu)))
                    if halted:
                        break
        except (Exception, NeedInput, EndOfInput) as error:
            events.append(('exception', type(error).__name__,
                           () if isinstance(error, TypeError) else error.args))
        finally:
            if slices is None:
                cpu.flush_debug()
    events.append(('stdout', out.getvalue()))
    events.append(('stderr', err.getvalue()))
    events.append(('memory', sha256(m.mem.mem).hexdigest()))


def program_line(program, detail=False):
    events = []
    for slices in (None, program.slices):
        m = machine(program, events)
        execute(m, slices, events)
    digest = sha256(repr(events).encode()).hexdigest()
    line = f'{program.number} {program.cpu} {program.size} {program.pc:04x} {digest}'
    if detail:
        return '\n'.join([line, repr(program), *map(repr, events)])
    return line


def session(name, src):
    import baseline
    from bc64.bc64_machine import Bc64, import_rom
    from bc64.bc64_web import WebEnvironment

    baseline.SRC = str(src)
    with tempfile.TemporaryDirectory(prefix='cpu_digest_') as work:
        measure = baseline.Measure(MACHINE, work)
        a, b = Path(work) / 'a.bdd', Path(work) / 'b.bdd'
        if name == 'calc':
            shutil.copyfile(measure.os_disk, a)
            shutil.copyfile(measure.h.UTILS_DISK, b)
            keys = b'ls\nb:\ntexted\nq\ncalc\n1+2\nq\nexit\n'
        else:
            shutil.copyfile(measure.bcc_disk, a)
            lib = measure.lib
            files = {f.upper(): measure.ftool_text.encode_text(lib.read_source(f))[0]
                     for f in ('texted.b', *lib.HEADERS)}
            b = Path(measure.with_files(files, lib.ATTR_RW))
            keys = b'bcc b:texted\n'
        env = WebEnvironment()
        env.keys.extend(keys.replace(b'\n', b'\r'))
        m = Bc64(env, False, random_seed=0, machine=MACHINE)
        import_rom(measure.h.ROM, env, m.mem)
        m.write_top_kil()
        try:
            m.floppydrive.insert('A', str(a))
            m.floppydrive.insert('B', str(b))
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                halted = m.run(2_000_000)
        finally:
            m.floppydrive.eject('A')
            m.floppydrive.eject('B')
        # The web test's calc script includes an unknown command before quitting.
        markers = (b'A>ls', b'TextEd', b'calc>', b'B>exit') if name == 'calc' else (b'A>bcc b:texted',)
        if halted != (name == 'calc') or not all(mark in env.output for mark in markers):
            raise ValueError(f'{name} session did not reach expected stop')
        digest = sha256(repr((state(m.cpu), out.getvalue(), err.getvalue())).encode())
        for data in (env.output, m.mem.mem, a.read_bytes(), b.read_bytes()):
            digest.update(sha256(data).digest())
        return f'{name} {m.instructions_executed} {digest.hexdigest()}'


def select_tree(src):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(src))


def missing_session_files(src):
    missing = [path for path in DISCS if not (src / path).is_file()]
    # Older ROMs can remain after a rebuild. Check the one the sessions load.
    harness = src / 'tests/e2e_harness.py'
    if harness.is_file():
        rom = Path(runpy.run_path(str(harness))['ROM'])
        if not rom.is_file():
            missing.append(str(rom.relative_to(src)))
    else:
        missing.append('tests/e2e_harness.py')
    return missing


def batch(seed, numbers):
    return [program_line(generate(seed, n)) for n in numbers]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--seed', type=int, default=303)
    parser.add_argument('--programs', type=int, default=32768, help='total programs (default 32768)')
    parser.add_argument('--steps', type=int, metavar='NUMBER', help='replay one zero-based program')
    parser.add_argument('--sessions', action=argparse.BooleanOptionalAction,
                        help='include both real sessions (default if built)')
    args = parser.parse_args(argv)
    src = args.root.resolve() / 'src'
    cpu_files = ('bc64/bc818x_cpu.py', 'bc64/bc8183_cpu.py')     # the second: before the rename in #303
    if not any((src / name).is_file() for name in cpu_files) or not (src / 'bc818x_isa.py').is_file():
        parser.error(f'missing emulator tree at {src}')
    if args.programs < 0 or (args.steps is not None and args.steps < 0):
        parser.error('program count and number must be nonnegative')
    if args.steps is not None:
        select_tree(src)
        print(program_line(generate(args.seed, args.steps), detail=True))
        return 0
    sessions = ()
    if args.sessions is not False:
        select_tree(src)
        missing = missing_session_files(src)
        if missing:
            message = 'unbuilt tree, missing ' + ', '.join(missing)
            if args.sessions:
                parser.error(message)
            print('Skipping sessions: ' + message, file=sys.stderr)
        else:
            sessions = ('calc', 'bcc')
    # Fresh interpreters keep imports local to the selected tree. Start the
    # longest jobs first and consume all futures in submission order.
    try:
        with ProcessPoolExecutor(6, mp_context=multiprocessing.get_context('spawn'),
                                 initializer=select_tree, initargs=(src,)) as pool:
            real = [pool.submit(session, name, src) for name in sessions]
            jobs = [pool.submit(batch, args.seed, range(i, min(i + 64, args.programs)))
                    for i in range(0, args.programs, 64)]
            for job in real:
                print(job.result())
            for job in jobs:
                print(*job.result(), sep='\n')
    except (OSError, ValueError, ImportError) as error:
        parser.error(str(error))
    return 0


if __name__ == '__main__':
    sys.exit(main())
