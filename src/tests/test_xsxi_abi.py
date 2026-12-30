"""The xsxi rules of ABI v2 in the runtime and the bdos modules (#301): xsxi mirrors sys_stackhead.

Runs the real routines on a bc8186 CPU, headless (no ROM, no disc): the runtime's stack-head moves
(stackheadrll8, stackheadroll), the program-side bdio wrapper F_bdio_call (bdosha.basm) and the kernel
side of bdioa.basm (the bdio_call stub, bdio_run). The sources are pasted the way the flat build does
(one fragment per `.sect`, bc_stdlib) and assembled with the real assembler. A static check proves
that every shipped assembly module uses only the bc8186 forms BASM promotes (by the ISA table).
Nothing is printed.
"""
import contextlib
import dataclasses
import io
import os
import shutil
import sys
import tempfile
import unittest

SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BDOS = os.path.join(SRC, "bdos")
ASM_DIR = os.path.join(SRC, "bc81asmc")
for _path in (SRC, ASM_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)
if os.path.join(SRC, "bc") not in sys.path:
    sys.path.append(os.path.join(SRC, "bc"))

import bc81asmc
import bc818x_isa as isa
from bc_labels import asm_labels
from bc_stdlib import parse_module, runtime_fragments

MEMSIZE = 0x10000
HEAD = 0x3000            # the stack head of the code under test (its sys_stackhead cell)
DRIVER_AT = 0x2000


def read(path):
    with open(path, encoding="utf8", newline=None) as handle:
        return handle.read()


def closure(names, fragments, *more):
    """Texts of the fragments `names` and of every fragment they reach, in table order."""
    table = {f.name: f for f in fragments}
    for extra in more:
        table.update({f.name: f for f in extra})
    order = [f.name for f in fragments] + [f.name for extra in more for f in extra]
    wanted = set()
    todo = list(names)
    while todo:
        name = todo.pop()
        if name in wanted or name not in table:
            continue
        wanted.add(name)
        todo.extend(table[name].deps)
    return "".join(table[n].text for n in dict.fromkeys(order) if n in wanted)


def module_fragments(name):
    _exports, fragments = parse_module(read(os.path.join(BDOS, name + ".basm")), name)
    return fragments


def runtime_deps_of(fragments):
    """The runtime fragments the module fragments reference (labels and .defs the runtime defines)."""
    owner = {}
    for fragment in runtime_fragments:
        for label in asm_labels(fragment.text)[0]:
            owner.setdefault(label, fragment.name)
    names = []
    for fragment in fragments:
        names.extend(owner[label] for label in sorted(asm_labels(fragment.text)[1]) if label in owner)
    return names


def assemble(source, headers=()):
    """(start, bytes, labels) of `source` assembled for the bc8186 in a temp folder with the headers."""
    with tempfile.TemporaryDirectory() as tmp:
        for header in headers:
            shutil.copy(os.path.join(BDOS, header), os.path.join(tmp, header))
        path = os.path.join(tmp, "prog.basm")
        with open(path, "w", encoding="utf8", newline="") as handle:
            handle.write(source)
        with contextlib.redirect_stdout(io.StringIO()):
            context = bc81asmc.assemble_text(source, path, cpu=isa.CPU_BC8186)
    return context.startaddr, bytes(context.bytes), context.label_addresses


class Run:
    """One bc8186 CPU with the image loaded; registers set and read as numbers."""

    def __init__(self, image):
        from bc64 import bc64_env, bc64_mem, bc818x_cpu
        start, data, self.labels = image
        self.mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
        for i, byte in enumerate(data):
            self.mem.write_byte(start + i, byte)
        self.cpu = bc818x_cpu.Bc818x(self.mem, None, False, cpu=isa.CPU_BC8186)

    def pair(self, name, value=None):
        high, low = getattr(self.cpu, name[:2]), getattr(self.cpu, name[2:])
        if value is not None:
            high.set(value >> 8)
            low.set(value & 0xFF)
        return (high.get() << 8) | low.get()

    def word(self, addr, value=None):
        if value is not None:
            self.mem.write_byte(addr, value >> 8)
            self.mem.write_byte(addr + 1, value & 0xFF)
        return (self.mem.read_byte(addr) << 8) | self.mem.read_byte(addr + 1)

    def byte(self, addr, value=None):
        if value is not None:
            self.mem.write_byte(addr, value)
        return self.mem.read_byte(addr)

    def run(self, label):
        self.cpu.pc.set(self.labels[label])
        with contextlib.redirect_stdout(io.StringIO()):
            self.cpu.run()


def head_cell():
    return "sys_stackhead: .db 0x{0:02x}, 0x{1:02x}\n".format(HEAD >> 8, HEAD & 0xFF)


class StackHeadMoveTests(unittest.TestCase):
    """stackheadrll8 / stackheadroll write the new head, set xsxi to it, keep their documented outputs."""

    @classmethod
    def setUpClass(cls):
        driver = (".org 0x{0:04x}\n".format(DRIVER_AT)
                  + "run_rll8: cal :stackheadrll8\n          kil\n"
                  + "run_roll: cal :stackheadroll\n          kil\n")
        source = driver + closure(("stackheadrll8", "stackheadroll"), runtime_fragments) + head_cell()
        cls.image = assemble(source)

    def start(self):
        run = Run(self.image)
        run.pair("xsxi", 0x5555)
        run.pair("dsdi", 0x6666)
        return run

    def test_rll8_moves_the_head_sets_xsxi_and_keeps_csci(self):
        for move, expected in ((0x05, HEAD + 0x05), (0x85, HEAD - 0x05), (0x7F, HEAD + 0x7F)):
            with self.subTest(move=move):
                run = self.start()
                run.cpu.a.set(move)
                run.pair("csci", 0x1234)
                run.run("run_rll8")
                cell = self.image[2]["sys_stackhead"]
                self.assertEqual(run.word(cell), expected)
                self.assertEqual(run.pair("xsxi"), expected)
                self.assertEqual(run.pair("csci"), 0x1234)
                self.assertEqual(run.pair("dsdi"), cell)

    def test_roll_moves_the_head_sets_xsxi_and_returns_it_in_csci(self):
        for sub, move, expected in ((0x00, 0x0200, HEAD + 0x0200), (0x01, 0x0180, HEAD - 0x0180)):
            with self.subTest(sub=sub, move=move):
                run = self.start()
                run.cpu.a.set(sub)
                run.pair("csci", move)
                run.run("run_roll")
                cell = self.image[2]["sys_stackhead"]
                self.assertEqual(run.word(cell), expected)
                self.assertEqual(run.pair("xsxi"), expected)
                self.assertEqual(run.pair("csci"), expected)
                self.assertEqual(run.pair("dsdi"), cell)


class BdioCallWrapperTests(unittest.TestCase):
    """F_bdio_call (bdosha) reloads xsxi from its own program's head after the metacall; result kept."""

    @classmethod
    def setUpClass(cls):
        fragments = module_fragments("bdosha")
        names = runtime_deps_of(fragments) + ["poke16"]
        # at os_metacall (0x0008): the kernel side as the program sees it. It records the arguments,
        # leaves xsxi pointing at another head (bdos's) and returns the result in csci.
        fake = (".org 0x0008\n"
                "fake_meta: psh ds\n"
                "           psh di\n"
                "           mov dsdi, :got_csci\n"
                "           cal :poke16\n"
                "           pop ci\n"
                "           pop cs\n"
                "           mov dsdi, :got_dsdi\n"
                "           cal :poke16\n"
                "           mov ci, a\n"
                "           mov dsdi, :got_a\n"
                "           mov #dsdi, ci\n"
                "           mov csci, 0x1357\n"
                "           mov xsxi, csci\n"
                "           mov csci, 0x4242\n"
                "           mov dsdi, 0x9999\n"
                "           ret\n"
                "got_csci: .db 0x00, 0x00\n"
                "got_dsdi: .db 0x00, 0x00\n"
                "got_a: .db 0x00\n"
                "run_call: cal :F_bdio_call\n"
                "          kil\n")
        source = (fake + "".join(f.text for f in fragments)
                  + closure(names, runtime_fragments) + head_cell())
        cls.image = assemble("#include bdosh.h\n" + source, headers=("bdosh.h",))

    def test_xsxi_is_the_programs_head_and_the_result_is_intact(self):
        run = Run(self.image)
        self.assertEqual(self.image[2]["fake_meta"], 0x0008)
        run.byte(HEAD, 0x05)
        run.word(HEAD + 1, 0x1234)
        run.word(HEAD + 3, 0xABCD)
        run.pair("xsxi", HEAD)
        run.run("run_call")
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.pair("csci"), 0x4242)
        labels = self.image[2]
        self.assertEqual(run.byte(labels["got_a"]), 0x05)
        self.assertEqual(run.word(labels["got_csci"]), 0x1234)
        self.assertEqual(run.word(labels["got_dsdi"]), 0xABCD)


class KernelBoundaryTests(unittest.TestCase):
    """bdioa: the bdio_call stub and bdio_run set xsxi from bdos's own sys_stackhead."""

    @classmethod
    def setUpClass(cls):
        fragments = [f for f in module_fragments("bdioa")
                     if f.name in ("F_bdio_run", "F_bdio_install")]
        # com_run (bdoscom.basm) switches the banks; here it only calls the program at csci
        driver = (".org 0x{0:04x}\n".format(DRIVER_AT)
                  + "F_bdio_dispatch: kil\n"
                  + "run_run: cal :F_bdio_run\n         kil\n"
                  + "fake_prog: mov csci, 0x2468\n           mov xsxi, csci\n           ret\n")
        source = (driver + "".join(f.text for f in fragments)
                  + closure(runtime_deps_of(fragments), runtime_fragments) + head_cell())
        cls.image = assemble("#include bdioh.h\n" + source, headers=("bdioh.h",))
        with open(os.path.join(BDOS, "bdioh.h"), encoding="utf8") as handle:
            cls.defines = {parts[1]: int(parts[2], 0) for parts in (line.split() for line in handle)
                           if len(parts) == 3 and parts[0] == "#define" and parts[2].startswith("0x")}

    def test_bdio_call_stub_sets_xsxi_from_the_bdos_head_and_stores_the_arguments(self):
        run = Run(self.image)
        run.pair("xsxi", 0x1111)
        run.cpu.a.set(0x07)
        run.pair("csci", 0x1234)
        run.pair("dsdi", 0xABCD)
        run.run("bdio_call")
        self.assertEqual(run.cpu.pc.get(), self.image[2]["F_bdio_dispatch"])
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.byte(HEAD), 0x07)
        self.assertEqual(run.word(HEAD + 1), 0x1234)
        self.assertEqual(run.word(HEAD + 3), 0xABCD)

    def test_bdio_run_sets_xsxi_from_the_bdos_head_after_the_program(self):
        run = Run(self.image)
        run.word(HEAD, self.image[2]["fake_prog"])
        run.pair("xsxi", HEAD)
        com_run, fatal_sp = self.defines["COM_RUN"], self.defines["BDIO_VAR_FATAL_SP"]
        start, code, _ = assemble(".org 0x{0:04x}\n cal csci\n ret\n".format(com_run))
        for i, byte in enumerate(code):
            run.byte(start + i, byte)
        run.word(fatal_sp, 0x1234)
        run.run("run_run")
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.word(self.defines["BDIO_VAR_FATAL_STACKHEAD"]), HEAD)
        self.assertEqual(run.word(fatal_sp), 0x0000)


def promoted_only_forms():
    """The ISA table with every bc8186 form BASM does not promote made unavailable on any CPU."""
    promoted = set(isa.PROMOTED_FORM_KEYS)
    return tuple(form if form.cpu == isa.CPU_BC8183 or form.key in promoted
                 else dataclasses.replace(form, cpu="unpromoted") for form in isa.FORMS)


class PromotedFormsTests(unittest.TestCase):
    """Every shipped assembly module (runtime, bdos *a.basm) uses only bc8183 and promoted bc8186 forms."""

    def test_shipped_modules_assemble_with_the_promoted_forms_only(self):
        sources = [os.path.join(SRC, "bc", "runtime.basm")] + [
            os.path.join(BDOS, name) for name in sorted(os.listdir(BDOS)) if name.endswith("a.basm")]
        forms = promoted_only_forms()
        for path in sources:
            with self.subTest(os.path.basename(path)):
                text = read(path)
                with contextlib.redirect_stdout(io.StringIO()):
                    full = bc81asmc.assemble_text(text, path, obj=True)
                    only = bc81asmc.assemble_text(text, path, obj=True, cpu=isa.CPU_BC8186, forms=forms)
                self.assertEqual(bytes(only.object_bytes), bytes(full.object_bytes))

    def test_an_unpromoted_form_is_rejected_by_the_check(self):
        # every bc8186 form is promoted (#318), so the test demotes one itself
        text = ".global f\n.sect f\nf: mov csci, xsxi\n   ret\n"
        demoted = tuple(dataclasses.replace(form, cpu="unpromoted") if form.key == "mov.xsxi_get" else form
                        for form in promoted_only_forms())
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.basm")
            with contextlib.redirect_stdout(io.StringIO()):
                bc81asmc.assemble_text(text, path, obj=True, cpu=isa.CPU_BC8186, forms=promoted_only_forms())
                with self.assertRaises(bc81asmc.AssemblerError):
                    bc81asmc.assemble_text(text, path, obj=True, cpu=isa.CPU_BC8186, forms=demoted)


if __name__ == "__main__":
    unittest.main()
