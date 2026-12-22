class MemoryAccessError(Exception):
    # One refusal for every caller of MemBus: the CPU, the DMA, host code and tests.
    # Not an IndexError/ValueError, so the CPU can recognise it without catching unrelated host errors.
    def __init__(self, kind, addr, value=None, value_fault=False):
        self.kind = kind
        self.addr = addr
        self.value = value
        if value_fault:
            text = "write of {} at {} is not a byte".format(hex(value), hex(addr))
        else:
            text = "{} outside memory at {}".format(kind, hex(addr))
        super().__init__(text)


class MemBus:
    def __init__(self, env, size):
        self.env = env
        self.size = size
        self.mem = bytearray(size)
    def write_byte(self, addr, byte):
        # Never wraps or masks: a bad address or value is refused. The address is reported when both are bad.
        if addr < 0:
            raise MemoryAccessError('write', addr, byte)
        try:
            self.mem[addr] = byte
        except IndexError:
            raise MemoryAccessError('write', addr, byte) from None
        except ValueError:
            if addr >= self.size:
                raise MemoryAccessError('write', addr, byte) from None
            raise MemoryAccessError('write', addr, byte, value_fault=True) from None
        #self.env.log("MEM WRITE AT 0x{0:04x} VAL 0x{1:02x}".format(addr, byte)) 
    def read_byte(self, addr):
        if addr < 0:
            raise MemoryAccessError('read', addr)
        try:
            val = self.mem[addr]
        except IndexError:
            raise MemoryAccessError('read', addr) from None
        #self.env.log("MEM READ AT 0x{0:04x} VAL 0x{1:02x}".format(addr, val))
        return val
