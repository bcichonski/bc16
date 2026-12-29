"""Original source positions for the host B compiler."""
import re
from bisect import bisect_right
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Location:
    file: str
    line: int
    column: int
    text: str

    @classmethod
    def first(cls, file, line, text):
        """The first non-blank character, with tabs counting as one column."""
        return cls(file, line, len(text) - len(text.lstrip()) + 1, text)


class SourceMap:
    """Map zero-based offsets in the joined text to one-based source locations."""

    def __init__(self, filename):
        self.filename = filename
        self.starts = []
        self.lines = []
        self.next_start = 0

    def add(self, text, location, replacements):
        self.starts.append(self.next_start)
        self.lines.append((location, replacements))
        self.next_start += len(text) + 1  # newline between retained lines

    def lookup(self, index):
        if not self.lines:
            return Location(self.filename, 1, 1, '')
        row = bisect_right(self.starts, max(0, index)) - 1
        location, replacements = self.lines[row]
        offset = max(0, index - self.starts[row])
        # Undo each expansion in order. Starts are offsets in the stripped original.
        for start, old_length, new_length in replacements:
            if offset < start:
                break
            if offset < start + new_length:
                offset = start
                break
            offset += old_length - new_length
        column = min(location.column + offset, len(location.text.rstrip()) + 1)
        return replace(location, column=column)


_TOKEN = re.compile(r'[^\s,;]+|.')


def syntax_error_message(error):
    """Use the assembler's short expected list or identify the unexpected token."""
    expected = sorted(map(str, error.expected))
    if 0 < len(expected) <= 5:
        items = expected[0] if len(expected) == 1 else ', '.join(expected[:-1]) + ' or ' + expected[-1]
        return 'syntax error: expected ' + items

    source, pos = error.stream, error.index
    while pos < len(source) and source[pos] in ' \t':
        pos += 1
    if pos >= len(source):
        found = 'end of file'
    elif source[pos] in '\r\n':
        found = 'end of line'
    else:
        found = "'" + _TOKEN.match(source, pos).group() + "'"
    return 'syntax error: unexpected ' + found
