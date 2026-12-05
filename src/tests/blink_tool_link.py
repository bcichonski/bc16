"""Helper of the BLINK tool-link e2e tests (#207): link a tool built in build/asm on the BC64 and check it."""
import os
import tempfile

import blink
import e2e_harness as h
import test_e2e_bcc64_blink as base
import test_e2e_bcc64_blink_link as link_tests

ASM = os.path.join(h.SRC, "build", "asm")
MANIFEST = os.path.join(h.SRC, "bcc.bddmanifest")


def disc_a_objects():
    """The .O names bcc.bdd provides (first column of bcc.bddmanifest)."""
    names = set()
    with open(MANIFEST, encoding="utf-8") as handle:
        for line in handle:
            fields = line.split()
            if fields and not fields[0].startswith("#") and fields[0].endswith(".O"):
                names.add(fields[0])
    return names


def check_tool_link(case, name):
    """BLINK on the BC64 links `name` from build/asm; the image equals blink.py's and the built `name`.prg."""
    oracle = h.read_bytes(os.path.join(ASM, name + ".prg"))
    provided = disc_a_objects()
    with tempfile.TemporaryDirectory() as tmp:
        _, lib, _ = link_tests.host_build(tmp, {}, [])
        link = blink.link_program(os.path.join(ASM, name), lib)
        case.assertTrue(link.ok, link.errors)
        case.assertEqual(oracle, link.image[:len(oracle)])
        objects = {}
        for module in link.modules:
            file_name = module.name.upper() + ".O"
            if file_name not in provided:
                with open(module.path, "rb") as handle:
                    objects[file_name] = handle.read()
        case.assertIn(name.upper() + ".O", objects)
        out, prg = link_tests.link_on_bc64(tmp, "bcc64_blink_" + name, name, objects)
    link_tests.BlinkLinkTests().check_identity(out, prg, name, link.image, len(link.kept), len(link.dropped))
    case.assertEqual(oracle, prg[1][:len(oracle)])
    case.assertEqual(-(-len(oracle) // h.SECTOR_SIZE), prg[0].length)
