#!/usr/bin/python3

from bc64.bc64_machine import Bc64, MACHINES, DEFAULT_MACHINE, import_rom, MEMORY_SIZE, TOP_ADDRESS, STACK_TOP
from bc64 import bc64_env
import argparse
import json
import sys

EXIT_OK = 0
EXIT_LIMIT = 3

def positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid integer: {text!r}")
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value

def seed_int(text):
    try:
        value = int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid integer: {text!r}")
    if value < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return value

def build_parser():
    parser = argparse.ArgumentParser(
        prog='bc64.py',
        description='bc64 emulator. With a terminal on stdin and no option the console is used; '
                    'with --disk-a/--disk-b/--no-floppy/--tape-dir/--input/--output/--max-instructions, or with piped stdin, '
                    'the scripted (headless) environment is used '
                    'and keys are read from stdin unless --input FILE is given.')
    parser.add_argument('rom', nargs='?', help='ROM image loaded at 0x0000')
    parser.add_argument('trace', nargs='?', help='any word here turns the per-instruction trace on')
    parser.add_argument('--disk-a', metavar='FILE', help='disk image answered to the "Disk A name:" prompt')
    parser.add_argument('--disk-b', metavar='FILE', help='disk image answered to the "Disk B name:" prompt')
    parser.add_argument('--no-floppy', action='store_true',
                        help='do not attach a floppy drive (port 0x08 reads 0x00); conflicts with --disk-a and --disk-b')
    parser.add_argument('--tape-dir', metavar='DIR', help='directory where *.btap tape files are read and written')
    parser.add_argument('--input', metavar='FILE',
                        help='file with the keystrokes to type; "-" reads stdin (the default when stdin is piped)')
    parser.add_argument('--output', metavar='FILE', help='file receiving a copy of every printer byte')
    parser.add_argument('--stack-marks', metavar='FILE',
                        help='write CPU stack and bdos variable-stack marks as JSON when the run ends')
    parser.add_argument('--max-instructions', metavar='N', type=positive_int,
                        help='stop with exit code 3 after N instructions without a halt')
    parser.add_argument('--random-seed', metavar='N', type=seed_int,
                        help='seed the port 0x05 random generator (decimal or 0x-hex, at least 0) for a reproducible run')
    parser.add_argument('--machine', choices=list(MACHINES), default=DEFAULT_MACHINE,
                        help='machine profile: bc64 (bc8183 CPU) or bc64+ (bc8186 CPU), default %(default)s')
    return parser

def parse_args(argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.no_floppy and (args.disk_a is not None or args.disk_b is not None):
        parser.error('--no-floppy cannot be combined with --disk-a or --disk-b')
    return args

def stdin_is_tty():
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False

def is_headless(args):
    return stdin_is_tty() is False or args.no_floppy or any(value is not None for value in (
        args.disk_a, args.disk_b, args.tape_dir, args.input, args.output, args.max_instructions))

def make_env(args, trace):
    if not is_headless(args):
        return bc64_env.Environment()
    input_source = args.input
    if input_source is None and not stdin_is_tty():
        input_source = '-'
    return bc64_env.ScriptedEnvironment(
        debug=trace, disk_a=args.disk_a, disk_b=args.disk_b, tape_dir=args.tape_dir,
        input_source=input_source, output_path=args.output)

def main(argv):
    """Runs the emulator. argv includes the program name. Returns the exit code:
    0 halt or end of input, 3 instruction limit; 2 usage error (SystemExit from argparse);
    an exception in the emulator propagates (Python exits with 1)."""
    args = parse_args(argv[1:])
    trace = args.trace is not None
    env = make_env(args, trace)
    try:
        computer = Bc64(env, trace, args.no_floppy, args.random_seed, args.machine)
        if args.rom is not None:
            import_rom(args.rom, env, computer.mem)
        computer.write_top_kil()
        marks = None
        if args.stack_marks is not None:
            from bc64.bc64_marks import StackMarks
            marks = StackMarks(computer.cpu)
        try:
            halted = computer.run(args.max_instructions)
        except bc64_env.EndOfInput:
            return EXIT_OK
        finally:
            if marks is not None:
                with env.open_file_to_write(args.stack_marks) as handle:
                    env.write_bytes(handle, json.dumps(marks.finish()).encode('utf-8'))
        if not halted:
            print(f"bc64: stopped after {args.max_instructions} instructions without a halt", file=sys.stderr)
            return EXIT_LIMIT
        dump_mem('bc64.dmp', env, computer.mem)
        return EXIT_OK
    finally:
        if hasattr(env, 'close'):
            env.close()

def dump_mem(file, env, mem):
    fhandle = env.open_file_to_write(file)
    i = 0
    while i < MEMORY_SIZE:
        byte = mem.read_byte(i)
        env.write_byte(fhandle, byte)
        i+=1
    env.close_file(fhandle)

if __name__ == "__main__":
    sys.exit(main(sys.argv))
