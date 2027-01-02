from bc64 import bc64_env
from bc64 import bc64_io
import argparse
import sys
import ftool_mkdisc
import ftool_text

env = bc64_env.Environment()

def btap2bin(finname,foutname):
    finHandle = env.open_file_to_read(finname)
    foutHandle = env.open_file_to_write(foutname)

    i = 0
    byte = 0
    preamble = 0
    while True:
        b = env.read_byte(finHandle)
        if not b:
            break

        if ord(b) > 0:
            byte += 2**i
        i += 1
        if i > 7:
            preamble += 1
            if preamble > 24:
                env.write_byte(foutHandle, byte)
            i = 0
            byte = 0

    env.close_file(finHandle)
    env.close_file(foutHandle)

def checkargs(no, argv):
    lenargv=len(argv)-1
    if lenargv < no:
        env.log("not enough arguments, {} found where it should be at least {}".format(lenargv, no))
        exit(1)

sectorSize = bc64_io.FloppyDriveV1.SECTOR_SIZE
DEFAULT_GEOMETRY = bc64_io.DEFAULT_GEOMETRY
tracks, sectors = DEFAULT_GEOMETRY

def createbdd(fname, geometry=DEFAULT_GEOMETRY):
    fhandle = env.open_file_to_write(fname)
    env.write_bytes(fhandle, bytes(geometry.image_size))
    env.close_file(fhandle)

def dumpsector(fname, track, sector, length, geometry=DEFAULT_GEOMETRY):
    env.log('dump sector file {} track {} sector {}'.format(fname, track, sector))
    fhandle = env.open_file_to_read(fname)
    position = (track * geometry.sectors + sector) * sectorSize
    env.move_file_handle(fhandle, position)
    buf = env.read_bytes(fhandle, sectorSize * length)
    env.close_file(fhandle)

    i = 0
    line = ''
    for val in buf:
        line += '{0:02x} '.format(val)
        i += 1
        if i == 16:
            env.log(line)
            line = ''
            i = 0

    if i != 0:
        env.log(line)

def exportsector(fname, fsectorname, track, sector, geometry=DEFAULT_GEOMETRY):
    env.log('export sector file {} track {} sector {} to file {}'.format(fname, track, sector, fsectorname))
    fhandle = env.open_file_to_read(fname)
    position = (track * geometry.sectors + sector) * sectorSize
    env.move_file_handle(fhandle, position)
    buf = env.read_bytes(fhandle, sectorSize)
    env.close_file(fhandle)
    fhandle = env.open_file_to_write(fsectorname)
    env.write_bytes(fhandle, buf)
    env.close_file(fhandle)

def importsector(fsectorname, fname, track, sector, geometry=DEFAULT_GEOMETRY):
    env.log('import sector file {} to {} track {} sector {}'.format(fsectorname, fname, track, sector))
    fhandle = env.open_file_to_read(fsectorname)
    fouthandle = env.open_file_to_readwrite(fname)
    position = (track * geometry.sectors + sector) * sectorSize
    env.move_file_handle(fouthandle, position)
    buf = env.read_bytes(fhandle, sectorSize)
    i = 0;
    while len(buf) > 0:
        env.write_bytes(fouthandle, buf)
        buf = env.read_bytes(fhandle, sectorSize)
        i += 1
    
    env.close_file(fhandle)
    env.close_file(fouthandle)
    env.log('{} sectors imported'.format(i))

def mkdisc(fmanifest, fname, geometry=DEFAULT_GEOMETRY):
    env.log('make disc {} from manifest {}'.format(fname, fmanifest))
    try:
        image = ftool_mkdisc.mkdisc(fmanifest, fname, geometry)
    except ftool_mkdisc.MkdiscError as e:
        print('mkdisc: error: {}'.format(e), file=sys.stderr)
        sys.exit(1)
    free = ftool_mkdisc.free_sectors_of_image(image, geometry)
    env.log('mkdisc: {}: {} free sectors'.format(fname, free))

def importtext(fdisc, ftext, name, geometry=DEFAULT_GEOMETRY):
    env.log('import text {} to {} as {}'.format(ftext, fdisc, name))
    try:
        print(ftool_text.import_text(fdisc, ftext, name, geometry))
    except ftool_text.TextError as e:
        print('importtext: error: {}'.format(e), file=sys.stderr)
        sys.exit(1)

def exporttext(fdisc, name, ftext, options, geometry=DEFAULT_GEOMETRY):
    env.log('export text {} from {} to {}'.format(name, fdisc, ftext))
    try:
        if options not in ([], ['--numbers']):
            raise ftool_text.TextError('unexpected argument "{}" (only --numbers is allowed, as the last argument)'.format(
                ' '.join(options)))
        print(ftool_text.export_text(fdisc, name, ftext, numbers=bool(options),
                                     geometry=geometry))
    except ftool_text.TextError as e:
        print('exporttext: error: {}'.format(e), file=sys.stderr)
        sys.exit(1)

def main(argv=None):
    if argv is None:
        argv = sys.argv

    env.log("ftool v1.0")

    parser = argparse.ArgumentParser(prog='ftool', allow_abbrev=False)
    parser.add_argument('--geometry', type=bc64_io.parse_geometry,
                        metavar='TRACKSxSECTORS', default=DEFAULT_GEOMETRY,
                        help='disc geometry (default 128x16)')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv[1:])
    geometry = args.geometry
    argv = [argv[0], *args.command]
    checkargs(1, argv)
    command = argv[1]

    if command=="btap2bin":
        checkargs(3, argv)
        btap2bin(argv[2],argv[3])
    elif command=='createbdd':
        checkargs(2, argv)
        createbdd(argv[2], geometry)
    elif command=='dumpsector':
        checkargs(5, argv)
        dumpsector(argv[2], int(argv[3]), int(argv[4]), int(argv[5]), geometry)
    elif command=='exportsector':
        checkargs(5, argv)
        exportsector(argv[2], argv[3], int(argv[4]), int(argv[5]), geometry)
    elif command=='importsector':
        checkargs(5, argv)
        importsector(argv[2], argv[3], int(argv[4]), int(argv[5]), geometry)
    elif command=='mkdisc':
        checkargs(3, argv)
        mkdisc(argv[2], argv[3], geometry)
    elif command=='importtext':
        checkargs(4, argv)
        importtext(argv[2], argv[3], argv[4], geometry)
    elif command=='exporttext':
        checkargs(4, argv)
        exporttext(argv[2], argv[3], argv[4], argv[5:], geometry)
    else:
        env.log('Unknown command: {}'.format(command))

    env.log('Done')

if __name__ == '__main__':
    main()
