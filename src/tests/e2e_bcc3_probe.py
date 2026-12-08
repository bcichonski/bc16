"""The op probe of BCC3 (#108 D12): B sources written for the tests, not part of the corpus.

Derived from the BCC2 probe (e2e_bcc2_probe.py) with what only BCC3 needs: strings of at most 254 bytes (a longer
one is the BCC3 error `string longer than 254 bytes`), raw asm that also uses the runtime constant os_metacall, and a header with
function bodies, so local functions: `later` is called before its definition, `unused` never. Every op of the C27 table
(src/bc/bc_ir.py), long and short variable offsets and ENTER/LEAVE, forward and backward jumps, strings in several
functions, LINK and all three ADDR kinds. Used by test_e2e_bcc64_bcc3_probe (on the BC64) and test_bcc3_probe_ops
(host only).
"""
import e2e_bcc2_probe as bcc2_probe

LONG_STRING = "0123456789abcdef" * 15   # 240 bytes: LDSD, within the 254 of BCC3
BIG_WORDS = bcc2_probe.BIG_WORDS

LOCAL_HEADER = b"""word later();
word first()
{
    return later() + "first";
}
word later()
{
    return "later";
}
word unused()
{
    return "unused";
}
"""


def probe_source():
    """The main source as bytes (copied as PROBE.B); it includes loc.h."""
    text = bcc2_probe.probe_source().decode("ascii")
    text = text.replace(bcc2_probe.LONG_STRING, LONG_STRING)
    text = text.replace("#code 0x6000", "#include loc.h\n#code 0x6000", 1)
    text = text.replace("    asm 0x01, 0x02;\n", "    asm 0x01, 0x02;\n    asm :os_metacall, lo(:os_metacall), 0x04;\n", 1)
    text = text.replace("    x <- ops(1, 2, 3) + big();", "    x <- ops(1, 2, 3) + big() + first();", 1)
    return text.encode("ascii")


def probe_sources(std_header):
    """{file: bytes} for the host compile and the test: the probe, its header, std.h."""
    return {"probe.b": probe_source(), "loc.h": LOCAL_HEADER, "std.h": std_header}
