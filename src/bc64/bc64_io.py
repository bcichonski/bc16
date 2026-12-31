from bc64 import bc818x_cpu
import random
import datetime
import re
from typing import NamedTuple

class IODevice:
    def __init__(self):
        self.io_port = None
    def read_byte(self):
        pass
    def write_byte(self):
        pass

class TerminalPrinter(IODevice):
    DEFAULT_IO_PORT = 0x1
    READY = 0x40
    def __init__(self, env):
        self.env = env
        self.io_port = TerminalPrinter.DEFAULT_IO_PORT
    def read_byte(self):
        return TerminalPrinter.READY
    def write_byte(self, byte):
        self.env.write_char(byte)

class TerminalKeyboard(IODevice):
    DEFAULT_IO_PORT = 0x0
    def __init__(self, env):
        self.env = env
        self.io_port = TerminalKeyboard.DEFAULT_IO_PORT
    def read_byte(self):
        return ord(self.env.get_char())
    def write_byte(self, byte):
        pass

class TapeRecorder(IODevice):
    DEFAULT_IO_PORT = 0x2
    READY = 0x10
    TAPE4WRITE = 0x40
    TAPE4READ = 0x80
    MOVE = 0x20
    ERROR = 0x08
    DX = 0x1
    TX = 0x2
    F_READY = bc818x_cpu.FlagsRegister.B4
    F_TAPE4WRITE = bc818x_cpu.FlagsRegister.B6
    F_TAPE4READ = bc818x_cpu.FlagsRegister.B7
    F_MOVE = bc818x_cpu.FlagsRegister.B5
    F_ERROR = bc818x_cpu.FlagsRegister.B3
    F_DX = bc818x_cpu.FlagsRegister.B0
    F_TX = bc818x_cpu.FlagsRegister.B1
    HALF_BYTE = 0x80

    def __init__(self, env):
        self.state = bc818x_cpu.FlagsRegister(0xff)
        self.state.set_flag(TapeRecorder.F_DX, 0x0)
        self.intstate = TapeRecorder.READY
        self.env = env
        self.end_of_tape = False
        self.file_handle = None
        self.file_open = False
        self.cassette = None
        self.set_state(TapeRecorder.READY)
        self.io_port = TapeRecorder.DEFAULT_IO_PORT
        random.seed()

    def read_byte(self):
        if not self.end_of_tape and self.file_open and self.intstate == TapeRecorder.MOVE and self.state.get_flag(TapeRecorder.F_TAPE4READ):
           data = self.env.read_byte(self.file_handle)
           if not data:
               self.enter_end_of_tape()
           else:
               self.state.set_flag(TapeRecorder.F_TX, True)
               self.state.set_flag(TapeRecorder.F_DX, ord(data) > 0)
        return self.state.get()
    
    def enter_end_of_tape(self):
        # sticky end-of-tape status (TAPE4READ + ERROR); only the ready command leaves it
        self.end_of_tape = True
        self.state.set_flag(TapeRecorder.F_TAPE4READ, True)
        self.state.set_flag(TapeRecorder.F_TAPE4WRITE, False)
        self.state.set_flag(TapeRecorder.F_ERROR, True)
        self.state.set_flag(TapeRecorder.F_READY, False)
        self.state.set_flag(TapeRecorder.F_MOVE, False)
        self.state.set_flag(TapeRecorder.F_TX, False)
        self.state.set_flag(TapeRecorder.F_DX, False)

    def write_byte(self,byte):
        if self.end_of_tape:
            leaves = (byte & TapeRecorder.TX) and not (byte & (TapeRecorder.TAPE4WRITE | TapeRecorder.TAPE4READ | TapeRecorder.MOVE)) and (byte & TapeRecorder.READY)
            if not leaves:
                return
        tx = bool(byte & TapeRecorder.TX == TapeRecorder.TX)
        if(tx):
            tape4write = bool(byte & TapeRecorder.TAPE4WRITE == TapeRecorder.TAPE4WRITE)
            if(tape4write):
                self.set_state(TapeRecorder.TAPE4WRITE)
            else:
                tape4read = bool(byte & TapeRecorder.TAPE4READ == TapeRecorder.TAPE4READ)
                if tape4read:
                    self.set_state(TapeRecorder.TAPE4READ)
                else:
                    move = bool(byte & TapeRecorder.MOVE == TapeRecorder.MOVE)
                    if(move):
                        self.set_state(TapeRecorder.MOVE)
                    else:
                        ready = bool(byte & TapeRecorder.READY == TapeRecorder.READY)
                        if ready:
                            self.set_state(TapeRecorder.READY)
                        else:
                            self.state.set_flag(TapeRecorder.F_TX, True)
                            self.state.set_flag(TapeRecorder.F_DX, bool(byte & TapeRecorder.DX == TapeRecorder.DX))
                            if self.state.get_flag(TapeRecorder.F_TAPE4WRITE):
                                self.write_bit()
                            elif self.state.get_flag(TapeRecorder.F_TAPE4READ):
                                self.read_bit()
            self.state.set_flag(TapeRecorder.F_TX, False)

    def read_bit(self):
        if not self.file_open:
            return  # no open file: device errors are statuses, never raised
        if(self.state.get_flag(TapeRecorder.F_TX)==True):
            data = self.env.read_byte(self.file_handle)
            if not data:
                self.enter_end_of_tape()
                return
            self.state.set_flag(TapeRecorder.F_DX, ord(data) > 0)
            self.state.set_flag(TapeRecorder.F_TX, False)
    def get_random(self, up=0xff):
        return random.randint(0,up)
    def write_bit(self):
        if not self.file_open:
            return  # no open file: device errors are statuses, never raised
        if(self.state.get_flag(TapeRecorder.F_TX)):
            bit = self.state.get_flag(TapeRecorder.F_DX)
            #byte = self.get_random(TapeRecorder.HALF_BYTE-1)
            byte = 0
            if bit:
                 #byte = byte | TapeRecorder.HALF_BYTE
                 byte = 1
            self.env.write_byte(self.file_handle, byte)
            self.state.set_flag(TapeRecorder.F_TX, False)
            #self.env.log("]> tape write 0x{0:02x}".format(byte))
    def set_state(self, newstate):
        if self.intstate != newstate:
            self.env.log("tape recorder state changed from 0x{0:02x} to 0x{1:02x}".format(self.intstate, newstate))
        if newstate == TapeRecorder.READY:
            if self.intstate == TapeRecorder.MOVE or self.end_of_tape:
                self.close()
            self.end_of_tape = False
            ready = True
            write = False
            read = False
            move = False
            error = False
        elif newstate == TapeRecorder.TAPE4WRITE:
            if(self.intstate == TapeRecorder.READY):
                if self.env.media_prompts:
                    filename = self.env.get_string("Type name of the tape to write: ")
                    filename += ".btap"
                else:
                    filename = self.cassette
                try:
                    if filename is None:
                        raise OSError("no cassette in the tape recorder")
                    self.openwrite(filename)
                    self.intstate = newstate
                    error = False
                except Exception as e:
                    self.env.log(str(e))
                    if self.env.media_prompts:
                        print(str(e))
                    error = True
                    newstate = TapeRecorder.ERROR
                ready = True
                write = True
                read  = False
                move  = False
            else:
                ready = False
                write = False
                read  = False
                move  = False
                error = True
        elif newstate == TapeRecorder.TAPE4READ:
            if(self.intstate == TapeRecorder.READY):
                if self.env.media_prompts:
                    filename = self.env.get_string("Type name of the tape to read: ")
                    filename += ".btap"
                else:
                    filename = self.cassette
                try:
                    if filename is None:
                        raise OSError("no cassette in the tape recorder")
                    self.openread(filename)
                    self.intstate = newstate
                    error = False
                except:
                    error = True
                    newstate = TapeRecorder.ERROR
                ready = True
                write = False
                read  = True
                move  = False
            else:
                ready = False
                write = False
                read  = False
                move  = False
                error = True
        elif newstate == TapeRecorder.MOVE:
            if(self.intstate == TapeRecorder.TAPE4READ or
               self.intstate == TapeRecorder.TAPE4WRITE):
                ready = False
                move = True
                error = False
                write = self.state.get_flag(TapeRecorder.F_TAPE4WRITE)
                read = self.state.get_flag(TapeRecorder.F_TAPE4READ)
            else:
                ready = False
                write = False
                read = False
                move = False
                error = True
        self.intstate = newstate
        self.state.set_flag(TapeRecorder.F_READY, ready)
        self.state.set_flag(TapeRecorder.F_TAPE4WRITE, write)
        self.state.set_flag(TapeRecorder.F_TAPE4READ, read)
        self.state.set_flag(TapeRecorder.F_MOVE, move)
        self.state.set_flag(TapeRecorder.F_ERROR, error)

    def openread(self, filename):
        self.file_handle = self.env.open_file_to_read(filename)
        self.file_open = True

    def openwrite(self, filename):
        self.file_handle = self.env.open_file_to_write(filename)
        self.file_open = True

    def close(self):
        if self.file_handle is not None:
            self.env.close_file(self.file_handle)
        self.file_handle = None
        self.file_open = False

    def insert(self, path):
        # host-managed media: the cassette in the deck (None = no cassette); path used as given
        if self.file_handle is not None:
            self.close()
            self.enter_end_of_tape()
        self.cassette = path

    def eject(self):
        self.insert(None)

class IOBus:
    # Ports 0-15 can hold a device; an entry is None when empty. The register forms of IN and OUT can name
    # any number, so reads and writes check the range.
    PORT_COUNT = 16
    def __init__(self):
        self.in_ports = [None] * IOBus.PORT_COUNT
        self.out_ports = [None] * IOBus.PORT_COUNT
    def add_device(self, device):
        port = device.io_port
        if not isinstance(port, int) or not 0 <= port < IOBus.PORT_COUNT:
            raise ValueError('device port %r is outside 0-%d' % (port, IOBus.PORT_COUNT - 1))
        self.in_ports[port] = device.read_byte
        self.out_ports[port] = device.write_byte
    def read_byte(self, port):
        if not 0 <= port < IOBus.PORT_COUNT or self.in_ports[port] is None:
            raise KeyError(port)
        return self.in_ports[port]()
    def write_byte(self, port, val):
        if not 0 <= port < IOBus.PORT_COUNT or self.out_ports[port] is None:
            raise KeyError(port)
        self.out_ports[port](val)

class Clock(IODevice):
    DEFAULT_IO_PORT = 0x03
    STATE_READY = 0x80
    STATE_ERROR = 0xff
    STATE_TIME_HOUR = 0x01
    STATE_TIME_MINUTE = 0x02
    STATE_TIME_SECOND = 0x03
    STATE_DATE_YEAR = 0x11
    STATE_DATE_MONTH = 0x12
    STATE_DATE_DAY = 0x13
    COMMAND_GETTIME = 0x01
    COMMAND_GETDATE = 0x02
    COMMAND_RESET = 0xff

    def __init__(self, env):
        self.env = env
        self.io_port = Clock.DEFAULT_IO_PORT
        self.state = Clock.STATE_READY

    def read_byte(self):
        if(self.state == Clock.STATE_READY):
            return Clock.STATE_READY
        elif(self.state == Clock.STATE_TIME_HOUR):
            self.state = Clock.STATE_TIME_MINUTE
            return self.currtime.hour
        elif(self.state == Clock.STATE_TIME_MINUTE):
            self.state = Clock.STATE_TIME_SECOND
            return self.currtime.minute
        elif(self.state == Clock.STATE_TIME_SECOND):
            self.state = Clock.STATE_READY
            return self.currtime.second
        elif(self.state == Clock.STATE_DATE_YEAR):
            self.state = Clock.STATE_DATE_MONTH
            return (self.currtime.year - 2000) & 0xff
        elif(self.state == Clock.STATE_DATE_MONTH):
            self.state = Clock.STATE_DATE_DAY
            return self.currtime.month & 0xff
        elif(self.state == Clock.STATE_DATE_DAY):
            self.state = Clock.STATE_READY
            return self.currtime.day & 0xff
        
        return Clock.STATE_ERROR
    
    def write_byte(self, byte):
        if (byte == Clock.COMMAND_RESET):
            self.state = Clock.STATE_READY
        elif (self.state == Clock.STATE_READY and byte == Clock.COMMAND_GETTIME):
            self.currtime = datetime.datetime.now()
            self.state = Clock.STATE_TIME_HOUR
            return
        elif (self.state == Clock.STATE_READY and byte == Clock.COMMAND_GETDATE):
            self.currtime = datetime.datetime.now()
            self.state = Clock.STATE_DATE_YEAR
            return
        
class RandomGenerator(IODevice):
    DEFAULT_IO_PORT = 0x05

    def __init__(self, env, seed=None):
        self.env = env
        self.io_port = RandomGenerator.DEFAULT_IO_PORT
        # seed None: seeded from the system; an int makes the byte sequence reproducible
        self.rnd = random.Random(seed)

    def read_byte(self):
        return self.rnd.randint(0x00, 0xff)
    
    def write_byte(self, byte):
        None

class MemoryBusPort(IODevice):
    """One port of the memory bus chip, controlling two adjacent slots."""
    FIRST_SLOT = {0x6: 0, 0x4: 2}

    def __init__(self, mem, port):
        self.mem = mem
        self.io_port = port
        self.first = self.FIRST_SLOT[port]

    def read_byte(self):
        mapping = self.mem.mapping
        return (mapping[self.first] << 4) | mapping[self.first + 1]

    def write_byte(self, byte):
        # Register-form OUT can supply a 16-bit PC. Only its low byte reaches the chip.
        byte &= 0xff
        mapping = list(self.mem.mapping)
        for slot, bank in enumerate((byte >> 4, byte & 0xf), self.first):
            if bank != 0xf:
                mapping[slot] = bank % self.mem.bank_count
        self.mem.map_slots(mapping)


class NoFloppyDrive(IODevice):
    """Stands in for the floppy drive port when no drive is attached: reads 0x00, ignores writes."""
    DEFAULT_IO_PORT = 0x08
    def __init__(self):
        self.io_port = NoFloppyDrive.DEFAULT_IO_PORT
    def read_byte(self):
        return 0x00
    def write_byte(self, byte):
        pass

class FloppyDriveV1(IODevice):
    DEFAULT_IO_PORT = 0x08
    SECTOR_SIZE = 128
    SECTORS = 16
    TRACKS = 128

    CMD_PING = 0xf0
    CMD_CFG = 0xf1
    CMD_SETDRVA = 0xfa
    CMD_SETDRVB = 0xfb
    CMD_READSECT = 0xf2
    CMD_WRITESECT = 0xf3
    CMD_EJECT = 0xf4

    STATE_READY = 0x10
    STATE_FDDV1 = 0x01
    STATE_CFG1 = 0x02
    STATE_CFG2 = 0x03
    STATE_DRIVE_FAILURE = 0xe1
    STATE_READ_FAILURE = 0xe2
    STATE_WRITE_FAILURE = 0xe3
    STATE_RD1 = 0x04
    STATE_RD2 = 0x05
    STATE_WR1 = 0x06
    STATE_WR2 = 0x07

    def __init__(self, env, mem, tracks=TRACKS, sectors=SECTORS):
        self.tracks = tracks
        self.sectors = sectors
        self.env = env
        self.mem = mem
        self.io_port = FloppyDriveV1.DEFAULT_IO_PORT
        self.state = FloppyDriveV1.STATE_READY
        self.dmaaddr = None
        self.fileA_name = None
        self.fileB_name = None
        self.fileA_handle = None
        self.fileB_handle = None
        self.active_drive = 'A'

    def insert(self, drive, path):
        # host-managed media: path used as given (None = empty drive); closes the previous image
        if drive not in ('A', 'B'):
            raise ValueError("unknown drive {!r}".format(drive))
        handle = self.fileA_handle if drive == 'A' else self.fileB_handle
        if handle is not None:
            self.env.close_file(handle)
        if drive == 'A':
            self.fileA_name = path
            self.fileA_handle = None
        else:
            self.fileB_name = path
            self.fileB_handle = None

    def eject(self, drive):
        self.insert(drive, None)

    def read_byte(self):
        # self.env.log("FDD]>0x{0:02x}".format(self.state))
        return self.state
    
    def create_disk(self, name):
        handle = self.env.open_file_to_write(name)
        disksize = self.tracks * self.sectors * FloppyDriveV1.SECTOR_SIZE

        bytes = bytearray(disksize)
        self.env.write_bytes(handle, bytes)
        self.env.close_file(handle)
    
    def eject_disk(self, handle, name):
        if handle is None and name is not None:
            # disc not opened yet: a software eject still empties the drive (prompt mode asks again)
            return (None, None)
        if handle is not None:
            self.env.close_file(handle)
            self.env.log("Disk {}: {} ejected.".format(self.active_drive, name))
            return (None, None)
        
        return (handle, name)
    
    def check(self, handle, name, failure_state=STATE_READ_FAILURE):
        if self.sector < 0 or self.sector >= self.sectors:
            return (handle, name, failure_state)
        
        if self.track < 0 or self.track >= self.tracks:
            return (handle, name, failure_state)
        
        if name is None and not self.env.media_prompts:
            return (handle, name, failure_state)

        if name is None:
            name = self.env.get_string('Disk {} name:'.format(self.active_drive))
            if not name.endswith('.bdd'):
                name += '.bdd'

        if handle is None:
            if not self.env.file_exists(name):
                self.create_disk(name)
            handle = self.env.open_file_to_readwrite(name)

        return (handle, name, FloppyDriveV1.STATE_READY)
    
    def read_sector(self, handle, name):
        opened = handle is None
        (handle, name, state) = self.check(handle, name)
        if state != FloppyDriveV1.STATE_READY:
            return (handle, name, state)

        #self.env.log("FDD({0}:{1:02x},{2:02x})>[{3:04x}]".format(self.active_drive, self.track, self.sector, self.dmaaddr));
        position = (self.track * self.sectors + self.sector) * self.SECTOR_SIZE
        self.env.move_file_handle(handle, position)
        bytes = self.env.read_bytes(handle, FloppyDriveV1.SECTOR_SIZE)

        dmaaddr = self.dmaaddr
        try:
            for byte in bytes:
                self.mem.write_byte(dmaaddr & 0xffff, byte & 0xff)
                dmaaddr += 1
        except BaseException:
            if opened and handle is not None:
                self.env.close_file(handle)
            raise

        return (handle, name, FloppyDriveV1.STATE_READY)
    
    def write_sector(self, handle, name):
        (handle, name, state) = self.check(handle, name, FloppyDriveV1.STATE_WRITE_FAILURE)
        if state != FloppyDriveV1.STATE_READY:
            return (handle, name, state)

        bytes = bytearray(FloppyDriveV1.SECTOR_SIZE)

        i = 0
        while (i < FloppyDriveV1.SECTOR_SIZE):
            bytes[i] = self.mem.read_byte((self.dmaaddr + i) & 0xffff)
            i += 1

        position = (self.track * self.sectors + self.sector) * self.SECTOR_SIZE
        try:
            self.env.move_file_handle(handle, position)
            res = self.env.write_bytes(handle, bytes)
        except OSError:
            return (handle, name, FloppyDriveV1.STATE_WRITE_FAILURE)
        if res != FloppyDriveV1.SECTOR_SIZE:
            return (handle, name, FloppyDriveV1.STATE_WRITE_FAILURE)

        return (handle, name, FloppyDriveV1.STATE_READY)
    
    def write_byte(self, byte):
        # self.env.log("FDD<[0x{0:02x}".format(byte))
        # Parameter states first: a byte received in CFG1/CFG2/RD1/RD2/WR1/WR2 is data whatever its
        # value (even 0xf0..0xfb); commands are matched only outside those states.
        if self.state == FloppyDriveV1.STATE_CFG1:
            self.state = FloppyDriveV1.STATE_CFG2
            self.dmaaddr = byte
            return
        if self.state == FloppyDriveV1.STATE_CFG2:
            self.state = FloppyDriveV1.STATE_READY
            self.dmaaddr = self.dmaaddr * 256 + byte
            return
        if self.state == FloppyDriveV1.STATE_RD1:
            self.track = byte
            self.state = FloppyDriveV1.STATE_RD2
            return
        if self.state == FloppyDriveV1.STATE_RD2:
            self.sector = byte
            if self.active_drive == 'A':
                (self.fileA_handle, self.fileA_name, self.state) = self.read_sector(self.fileA_handle, self.fileA_name)
                return
            elif self.active_drive == 'B':
                (self.fileB_handle, self.fileB_name, self.state) = self.read_sector(self.fileB_handle, self.fileB_name)
                return
            self.state = FloppyDriveV1.STATE_DRIVE_FAILURE
            return
        if self.state == FloppyDriveV1.STATE_WR1:
            self.track = byte
            self.state = FloppyDriveV1.STATE_WR2
            return
        if self.state == FloppyDriveV1.STATE_WR2:
            self.sector = byte
            if self.active_drive == 'A':
                (self.fileA_handle, self.fileA_name, self.state) = self.write_sector(self.fileA_handle, self.fileA_name)
                return
            elif self.active_drive == 'B':
                (self.fileB_handle, self.fileB_name, self.state) = self.write_sector(self.fileB_handle, self.fileB_name)
                return
            self.state = FloppyDriveV1.STATE_DRIVE_FAILURE
            return
        if (byte == FloppyDriveV1.CMD_PING):
            self.state = FloppyDriveV1.STATE_READY | FloppyDriveV1.STATE_FDDV1
            return
        if (byte == FloppyDriveV1.CMD_CFG):
            self.state = FloppyDriveV1.STATE_CFG1
            return
        elif (byte == FloppyDriveV1.CMD_SETDRVA):
            self.active_drive = 'A'
            self.state = FloppyDriveV1.STATE_READY
            return
        elif (byte == FloppyDriveV1.CMD_SETDRVB):
            self.active_drive = 'B'
            self.state = FloppyDriveV1.STATE_READY
            return
        elif (byte == FloppyDriveV1.CMD_EJECT):
            if self.active_drive is None:
                self.state = FloppyDriveV1.STATE_DRIVE_FAILURE
                return
            if self.active_drive == 'A':
                (self.fileA_handle, self.fileA_name) = self.eject_disk(self.fileA_handle, self.fileA_name)
                return
            elif self.active_drive == 'B':
                (self.fileB_handle, self.fileB_name) = self.eject_disk(self.fileB_handle, self.fileB_name)
                return
            self.state = FloppyDriveV1.STATE_DRIVE_FAILURE
        elif byte == FloppyDriveV1.CMD_READSECT and self.state == FloppyDriveV1.STATE_READY:
            self.state = FloppyDriveV1.STATE_RD1
            return
        elif byte == FloppyDriveV1.CMD_WRITESECT and self.state == FloppyDriveV1.STATE_READY:
            self.state = FloppyDriveV1.STATE_WR1
            return
        
        self.state = FloppyDriveV1.STATE_DRIVE_FAILURE


class FloppyGeometry(NamedTuple):
    tracks: int
    sectors: int

    @property
    def disc_sectors(self):
        return self.tracks * self.sectors

    @property
    def image_size(self):
        return self.disc_sectors * FloppyDriveV1.SECTOR_SIZE


DEFAULT_GEOMETRY = FloppyGeometry(FloppyDriveV1.TRACKS, FloppyDriveV1.SECTORS)


def parse_geometry(text):
    """Parse the TRACKSxSECTORS option shared by bc64 and ftool."""
    if re.fullmatch(r'[0-9]+x[0-9]+', text):
        tracks, sectors = map(int, text.split('x'))
        if 1 <= tracks <= 255 and sectors in (16, 32, 64, 128):
            return FloppyGeometry(tracks, sectors)
    raise ValueError('expected 1-255 tracks x 16, 32, 64 or 128 sectors')
