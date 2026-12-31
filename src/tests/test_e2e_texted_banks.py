"""E2E: TextEd keeps its lines in the data banks 4 to 6 (#308).

A = os.bdd, B = a temp copy of utils.bdd with a text of the largest size put on it by the host, so only the edits
are typed. Every line is different, so a line read from the wrong bank or the wrong place shows. A Python dict
(number -> text) follows the edits and gives the expected output and the expected file.
"""
import os
import random
import re
import shutil
import tempfile
import unittest

import e2e_harness as h

LIMIT = 200000000
MAX_FILE = 255 * h.SECTOR_SIZE
WIDTH = 80
LF = b"\x13"
OUT_OF_MEMORY = b"Error. Out of memory."
TOO_BIG = b"Error. Text does not fit in a file (32640 bytes)."
ALL = b"p 0 65535"


def text_of(number, tag=b"line", width=WIDTH):
    """A text of exactly width characters that names its line."""
    return ((b"%s %d " % (tag, number)) * WIDTH)[:width - 1] + b"."


def encode(lines):
    """The TextEd file of {number: text}, without the padding of the last sector."""
    return b"".join(b"%d %s" % item + LF for item in sorted(lines.items())) + b"\x00"


def printed(lines):
    return [b"%d %s" % item for item in sorted(lines.items())]


def insert(lines, first, step, texts):
    """Script of one `i` command that is ended by an empty line; updates the model."""
    for i, text in enumerate(texts):
        lines[first + i * step] = text
    return b"i %d %d\n" % (first, step) + b"".join(t + b"\n" for t in texts) + b"\n"


def delete(lines, first, last):
    for number in [n for n in lines if first <= n <= last]:
        del lines[number]
    return b"d %d %d\n" % (first, last)


def run_texted(scenario, script, files=None):
    """Run the script inside TextEd; return ([(command, output lines)], {file name: bytes} of drive B)."""
    found = {}

    def inspect(paths):
        for entry in h.read_catalog(paths["b"]):
            if entry.ext == "TXT":
                name = "%s.%s" % (entry.name, entry.ext)
                found[name] = h.read_file(paths["b"], name)[1]

    with tempfile.TemporaryDirectory() as tmp:
        disc = shutil.copyfile(h.UTILS_DISK, os.path.join(tmp, "b.bdd"))
        for name, data in (files or {}).items():
            h.disc_put(disc, name, data, attributes=0x03)
        keys = os.path.join(tmp, "keys.txt")
        with open(keys, "wb") as handle:
            handle.write(b"b:\ntexted\n" + script + b"q\nexit\n")
        out = h.run_session(scenario, keys, disks={"a": h.OS_DISK, "b": disc}, max_instructions=LIMIT,
                            inspect=inspect)
    h.assert_markers(out, [b"Bye!", b"B>exit"])
    commands = []
    for part in out.replace(b"\r", b"").split(b"texted>")[1:]:
        rows = part.splitlines()
        commands.append((rows[0], rows[1:]))
    return commands, found


def undotted(rows):
    """The rows without the progress dots of the disc."""
    return [row for row in (r.lstrip(b".") for r in rows) if row]


def outputs(commands, command):
    return [rows for name, rows in commands if name == command]


class TextedBankTests(unittest.TestCase):
    maxDiff = 2000

    def assert_buffer(self, lines, rows):
        self.assertEqual(printed(lines), rows)

    def assert_file(self, lines, data):
        expected = encode(lines)
        self.assertEqual(expected, data[:len(expected)])
        self.assertEqual(bytes(len(data) - len(expected)), data[len(expected):])

    def test_largest_file_loads_saves_and_is_edited_in_all_banks(self):
        lines = {n: text_of(n) for n in range(959, 959 + 380)}
        full = encode(lines)
        self.assertEqual(MAX_FILE, len(full))
        original = dict(lines)
        script = b"l full.txt\n" + ALL + b"\ns copy.txt\n"
        # Lines of the first and the second bank are replaced; the first new place is in the third bank.
        for number in (960, 1100, 1148, 1149, 1300, 1338):
            script += insert(lines, number, 1, [text_of(number, b"new")])
        script += b"m\n"
        # Places in every bank become free: 960 and 1300 are in the last bank now.
        for first, last in ((959, 962), (1140, 1155), (1299, 1301), (1337, 1338)):
            script += delete(lines, first, last)
        # New lines take the free places, longer and shorter ones, in both directions.
        script += insert(lines, 1141, 2, [text_of(n, b"odd", 80) for n in range(1141, 1155, 2)])
        script += insert(lines, 1140, 2, [text_of(n, b"even", 20) for n in range(1140, 1155, 2)])
        script += insert(lines, 5, 10, [text_of(n, b"top", 30) for n in (5, 15, 25)])
        script += insert(lines, 60000, 1, [text_of(n, b"end", 80) for n in (60000, 60001, 60002)])
        script += ALL + b"\np 1140 1150\ns edited.txt\nl full.txt\n" + ALL + b"\nm\n"
        commands, files = run_texted("texted_banks_full", script, {"FULL.TXT": full})

        loads = outputs(commands, b"l full.txt")
        self.assertEqual([[b"loading full.txt...", b"017C lines loaded"]] * 2, [undotted(r) for r in loads])
        before, edited, again = outputs(commands, ALL)
        self.assert_buffer(original, before)
        self.assertEqual(full, files["COPY.TXT"])
        self.assert_buffer(lines, edited)
        self.assert_file(lines, files["EDITED.TXT"])
        self.assert_buffer(original, again)
        # `p` starts one line before the range.
        self.assertEqual([b"%d %s" % (n, lines[n]) for n in sorted(lines) if 1139 <= n <= 1150],
                         outputs(commands, b"p 1140 1150")[0])
        replaced, reloaded = [b"\n".join(rows) for rows in outputs(commands, b"m")]
        last = int(re.search(rb"last byte: ([0-9A-F]{4})", replaced).group(1), 16)
        self.assertGreaterEqual(last, 0xc000, "the edits must reach the third bank")
        self.assertIn(b"total lines: 380", reloaded)
        free = [int(re.search(rb"free memory: (\d+)", m).group(1)) for m in (replaced, reloaded)]
        self.assertGreater(free[1], free[0], "a load starts again with empty banks")

    def test_full_banks_stop_the_insert_and_keep_the_lines(self):
        lines = {n: text_of(n) for n in range(959, 959 + 380)}
        files = {"FULL.TXT": encode(lines)}
        # More lines than fit. The insert ends by itself, so the rest is read as commands: start them with `z`.
        numbers = range(2000, 2300)
        typed = [b"z" + text_of(n)[1:] for n in numbers]
        script = b"l full.txt\ni 2000 1\n" + b"".join(t + b"\n" for t in typed) + b"m\n" + ALL + b"\n"
        after = b"i 3000 1\n" + text_of(3000) + b"\n"
        script += after + b"d 1200 1200\ni 3001 1\n" + text_of(3001) + b"\n\n" + ALL + b"\ns big.txt\n"
        commands, found = run_texted("texted_banks_memory", script, files)

        insert_rows = outputs(commands, b"i 2000 1")[0]
        self.assertEqual(OUT_OF_MEMORY, insert_rows[-1])
        self.assertEqual(1, insert_rows.count(OUT_OF_MEMORY))
        stored = len(insert_rows) - 2  # the last typed line did not fit
        lines.update(zip(numbers[:stored], typed))
        self.assertLess(stored, len(typed))
        self.assertGreater(sum(map(len, lines.values())), 37900)
        first, second = outputs(commands, ALL)
        self.assert_buffer(lines, first)
        self.assertIn(b"total lines: %d" % len(lines), outputs(commands, b"m")[0])
        # Still full, then one deleted line makes room for one new line.
        self.assertEqual(OUT_OF_MEMORY, outputs(commands, b"i 3000 1")[0][-1])
        self.assertEqual([b"1 lines removed"], outputs(commands, b"d 1200 1200")[0])
        del lines[1200]
        lines[3001] = text_of(3001)
        self.assert_buffer(lines, second)
        self.assertEqual([b"saving big.txt...", TOO_BIG], outputs(commands, b"s big.txt")[0])
        self.assertNotIn("BIG.TXT", found)

    def test_text_one_byte_too_large_is_not_saved(self):
        lines = {n: text_of(n) for n in range(960, 960 + 380)}
        lines[1200] = text_of(1200, width=WIDTH - 1)
        full = encode(lines)
        self.assertEqual(MAX_FILE, len(full))
        script = b"l full.txt\n" + insert(lines, 1200, 1, [text_of(1200, b"new")]) + b"s big.txt\n" + ALL + b"\n"
        self.assertEqual(MAX_FILE + 1, len(encode(lines)))
        too_big = dict(lines)
        script += delete(lines, 1000, 1000) + b"s fits.txt\n"
        commands, files = run_texted("texted_banks_too_big", script, {"FULL.TXT": full})

        self.assertEqual([b"saving big.txt...", TOO_BIG], outputs(commands, b"s big.txt")[0])
        self.assertNotIn("BIG.TXT", files)
        self.assert_buffer(too_big, outputs(commands, ALL)[0])
        self.assertEqual([b"saving fits.txt...", b"017B lines saved"],
                         undotted(outputs(commands, b"s fits.txt")[0]))
        self.assert_file(lines, files["FITS.TXT"])

    def test_commands_on_an_empty_buffer(self):
        empty = b"p 0 65535\nd 0 65535\nm\ns none%d.txt\n"
        lines = {}
        script = empty % 1 + insert(lines, 10, 10, [b"ten", b"twenty", b"thirty"]) + ALL + b"\n"
        first = dict(lines)
        # Empty again after a delete of the first line and then of the rest.
        script += delete(lines, 10, 10) + ALL + b"\n"
        second = dict(lines)
        script += delete(lines, 0, 100) + empty % 2 + insert(lines, 7, 1, [b"seven", b"eight and more"])
        script += ALL + b"\ns last.txt\n"
        commands, files = run_texted("texted_banks_empty", script)

        shown = outputs(commands, ALL)
        self.assertEqual([[], printed(first), printed(second), [], printed(lines)], shown)
        self.assertEqual([[b"0 lines removed"]] * 2, outputs(commands, b"d 0 65535"))
        self.assertEqual([[b"1 lines removed"], [b"2 lines removed"]],
                         outputs(commands, b"d 10 10") + outputs(commands, b"d 0 100"))
        for rows in outputs(commands, b"m"):
            self.assertEqual([b"total lines: 0", b"from: 0 (0000) last byte: 0000"], rows[:2])
        for name in (b"none1.txt", b"none2.txt"):
            self.assertEqual([[b"saving " + name + b"...", b"0000 lines saved"]], outputs(commands, b"s " + name))
        self.assert_file(lines, files["LAST.TXT"])

    def test_mixed_edits_match_a_model(self):
        rng = random.Random(308)
        lines = {}
        # Line 1 stays the first line: an insert with the number of the first line goes before it.
        script = insert(lines, 1, 1, [b"first"])
        expected = []
        for step in range(60):
            if step % 4 == 3:
                low = rng.randrange(2, 60)
                script += delete(lines, low, low + rng.randrange(6))
            else:
                first = rng.randrange(2, 60)
                texts = [text_of(step * 10 + i, b"s", rng.randrange(8, WIDTH + 1)) for i in range(rng.randrange(1, 4))]
                script += insert(lines, first, rng.randrange(1, 4), texts)
            if step % 6 == 5:
                script += ALL + b"\nm\n"
                expected.append(dict(lines))
        commands, _ = run_texted("texted_banks_model", script)
        shown = outputs(commands, ALL)
        self.assertEqual(len(expected), len(shown))
        for want, rows, stats in zip(expected, shown, outputs(commands, b"m")):
            self.assert_buffer(want, rows)
            self.assertIn(b"total lines: %d" % len(want), stats)


if __name__ == "__main__":
    unittest.main()
