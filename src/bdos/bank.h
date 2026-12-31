#define BANK_FIRST 0x04
#define BANK_LAST 0x06
#define BANK_WINDOW 0x8000
#define BANK_SIZE 0x4000

word bank_get()
byte bank_map(byte slot, byte bank)
byte bank_restore(word map)
