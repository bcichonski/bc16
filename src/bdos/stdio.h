// printf directive characters ('%', 'n', 'x', 'w', 's'), used by F_printf in
// stdioa.basm. Hex, not 'c': bc pastes a module's #define values into the flat
// .basm as written, and the assembler takes no char immediates.
#define PRINTF_FORMATCHAR 0x25
#define PRINTF_NEWLINECHAR 0x6e
#define PRINTF_HEX8 0x78
#define PRINTF_HEX16 0x77
#define PRINTF_STRING 0x73

byte putdigit(byte digit)
byte putb(byte value)
byte putc(byte char)
byte putw(word value)
byte putwnl(word value)
byte putnl()
byte puts(word Pstr)
byte putsnl(word Pstr)
byte readsn(word Pbuf, byte maxlen)
byte putdecw(word value)
byte putdecwnl(word value)
byte printf(word PformatStr)***
