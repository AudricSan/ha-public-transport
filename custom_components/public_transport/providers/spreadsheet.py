"""A small reader of spreadsheets, with no dependency: `.xlsx` (zip + XML) and `.xls` (BIFF8 in an OLE2 container).

Only what open timetables need: each sheet's name and its cells (text, numbers, blank), read-only. Formulas are read as
the value they last had, dates are the numbers they are stored as. Everything is read from bytes in memory and bounded
in size; a file of another kind, another version (BIFF5 or older, an encrypted one), a damaged or truncated one is a
`SpreadsheetError`, never a guess. `open_workbook` reads either by looking at the first bytes.
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from xml.etree import ElementTree

Cell = str | float | None

# Limits: a timetable is a few hundred kilobytes; what asks for more is not one.
MAX_FILE = 32 << 20  # the file, and each part of it once unpacked
MAX_CELLS = 2_000_000
MAX_ROWS = 100_000
MAX_COLUMNS = 1024


class SpreadsheetError(ValueError):
    """A file that cannot be read as a spreadsheet (what is wrong with it is in the message)."""


@dataclass(frozen=True, slots=True)
class Sheet:
    """A sheet: its name and its rows (each as long as the row's last cell, `None` for an empty one)."""

    name: str
    rows: list[list[Cell]]


def open_workbook(data: bytes) -> list[Sheet]:
    """The sheets of a workbook, `.xlsx` or `.xls`."""
    if len(data) > MAX_FILE:
        raise SpreadsheetError("the spreadsheet is too big")
    if data[:4] == b"PK\x03\x04":
        return read_xlsx(data)
    if data[:8] == OLE_SIGNATURE:
        return read_xls(data)
    raise SpreadsheetError("not a spreadsheet (neither .xlsx nor .xls)")


class _Grid:
    """Cells put anywhere, then made rows."""

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], Cell] = {}

    def put(self, row: int, column: int, value: Cell) -> None:
        if row >= MAX_ROWS or column >= MAX_COLUMNS or len(self.cells) >= MAX_CELLS:
            raise SpreadsheetError("the sheet is too big")
        self.cells[row, column] = value

    def rows(self) -> list[list[Cell]]:
        if not self.cells:
            return []
        out: list[list[Cell]] = [[] for _ in range(max(row for row, _ in self.cells) + 1)]
        for (row, column), value in self.cells.items():
            line = out[row]
            line.extend([None] * (column + 1 - len(line)))
            line[column] = value
        return out


# ── .xlsx ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PACKAGE_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_REF = re.compile(r"([A-Z]+)(\d+)")


def _part(archive: zipfile.ZipFile, name: str) -> bytes:
    """A part of the package, unpacked within the limit."""
    try:
        with archive.open(name) as handle:
            data = handle.read(MAX_FILE + 1)
    except KeyError as err:
        raise SpreadsheetError(f"the spreadsheet has no {name}") from err
    if len(data) > MAX_FILE:
        raise SpreadsheetError("the spreadsheet is too big once unpacked")
    return data


def _xml(data: bytes) -> ElementTree.Element:
    # No entity or external definition is read: a document that declares any is refused, whatever the parser does.
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise SpreadsheetError("the spreadsheet holds a document type declaration")
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError as err:
        raise SpreadsheetError(f"damaged spreadsheet: {err}") from err


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


def _text(item: ElementTree.Element) -> str:
    """The text of a shared string: its runs, without the phonetic guides (`rPh`) written next to them."""
    parts = [t.text or "" for t in item.findall(f"{_MAIN}t")]
    for run in item.findall(f"{_MAIN}r"):
        parts.extend(t.text or "" for t in run.findall(f"{_MAIN}t"))
    return "".join(parts)


def read_xlsx(data: bytes) -> list[Sheet]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as err:
        raise SpreadsheetError(f"damaged spreadsheet: {err}") from err
    with archive:
        try:
            return _read_xlsx(archive)
        except (zipfile.BadZipFile, EOFError, OSError, ValueError, KeyError, NotImplementedError) as err:
            if isinstance(err, SpreadsheetError):
                raise
            raise SpreadsheetError(f"damaged spreadsheet: {err}") from err


def _read_xlsx(archive: zipfile.ZipFile) -> list[Sheet]:
    book = _xml(_part(archive, "xl/workbook.xml"))
    relations = {
        rel.get("Id"): rel.get("Target", "")
        for rel in _xml(_part(archive, "xl/_rels/workbook.xml.rels")).iter(f"{_PACKAGE_REL}Relationship")
    }
    strings: list[str] = []
    if "xl/sharedStrings.xml" in archive.namelist():
        strings = [_text(item) for item in _xml(_part(archive, "xl/sharedStrings.xml")).iter(f"{_MAIN}si")]
    sheets = []
    for entry in book.iter(f"{_MAIN}sheet"):
        target = relations.get(entry.get(f"{_REL}id"))
        if not target:
            raise SpreadsheetError("a sheet has no file in the spreadsheet")
        path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        sheets.append(Sheet(entry.get("name", ""), _xlsx_rows(_xml(_part(archive, path)), strings)))
    if not sheets:
        raise SpreadsheetError("the spreadsheet has no sheet")
    return sheets


def _xlsx_rows(root: ElementTree.Element, strings: list[str]) -> list[list[Cell]]:
    grid, row_number = _Grid(), -1
    for row in root.iter(f"{_MAIN}row"):
        row_number = int(row.get("r")) - 1 if row.get("r") else row_number + 1
        column = -1
        for cell in row.findall(f"{_MAIN}c"):
            found = _REF.fullmatch(cell.get("r") or "")
            column = _column(found[1]) if found else column + 1
            value = _xlsx_value(cell, strings)
            if value is not None:
                grid.put(row_number, column, value)
    return grid.rows()


def _xlsx_value(cell: ElementTree.Element, strings: list[str]) -> Cell:
    kind, raw = cell.get("t", "n"), cell.find(f"{_MAIN}v")
    if kind == "inlineStr":
        inline = cell.find(f"{_MAIN}is")
        return _text(inline) if inline is not None else None
    if raw is None or raw.text is None:
        return None
    if kind == "s":
        return strings[int(raw.text)]
    if kind in ("str", "e"):
        return raw.text
    if kind == "b":
        return float(raw.text == "1")
    return float(raw.text)


# ── .xls ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_END = 0xFFFFFFFE


def _ole_stream(data: bytes, wanted: tuple[str, ...]) -> bytes:
    """The stream of an OLE2 container (a compound file) with one of these names."""
    if len(data) < 512:
        raise SpreadsheetError("truncated spreadsheet")
    shift, mini_shift = struct.unpack_from("<HH", data, 30)
    if not (7 <= shift <= 16 and 1 <= mini_shift <= shift):
        raise SpreadsheetError("damaged spreadsheet: bad sector size")
    size, mini_size = 1 << shift, 1 << mini_shift
    fat_count, directory, _, cutoff, mini_first, mini_count, extra_first, extra_count = struct.unpack_from(
        "<IIIIIIII", data, 44
    )

    def sector(number: int) -> bytes:
        start = max(512, size) + number * size
        block = data[start : start + size]
        if number >= _END - 1 or len(block) < size:
            raise SpreadsheetError("truncated spreadsheet")
        return block

    # The sectors of the allocation table: 109 in the header, the others listed in chained sectors.
    listed = list(struct.unpack_from("<109I", data, 76))
    follow = extra_first
    for _ in range(extra_count):
        if follow >= _END - 1:
            break
        block = sector(follow)
        listed.extend(struct.unpack(f"<{size // 4}I", block))
        follow = listed.pop()
    fat: list[int] = []
    for number in listed[:fat_count]:
        fat.extend(struct.unpack(f"<{size // 4}I", sector(number)))

    def chain(first: int, table: list[int]) -> Iterator[int]:
        seen, current = set(), first
        while current < _END - 1:
            if current in seen or current >= len(table) or len(seen) * size > MAX_FILE:
                raise SpreadsheetError("damaged spreadsheet: bad sector chain")
            seen.add(current)
            yield current
            current = table[current]

    def read(first: int, length: int) -> bytes:
        return b"".join(sector(number) for number in chain(first, fat))[:length]

    entries = read(directory, MAX_FILE)
    found: dict[str, tuple[int, int]] = {}
    root = (0, 0)
    for offset in range(0, len(entries) - 127, 128):
        name_length = struct.unpack_from("<H", entries, offset + 64)[0]
        kind = entries[offset + 66]
        first, length = struct.unpack_from("<II", entries, offset + 116)
        name = entries[offset : offset + max(0, name_length - 2)].decode("utf-16-le", "replace")
        if kind == 5:
            root = (first, length)
        elif kind == 2:
            found.setdefault(name, (first, length))
    name = next((n for n in wanted if n in found), None)
    if name is None:
        raise SpreadsheetError("no workbook in the file (not a spreadsheet)")
    first, length = found[name]
    if length > MAX_FILE:
        raise SpreadsheetError("the spreadsheet is too big")
    if length >= cutoff:
        stream = read(first, length)
    else:
        # A small stream lives in the mini stream (the root's), cut in short sectors.
        mini_fat: list[int] = []
        for number in chain(mini_first, fat) if mini_count else ():
            mini_fat.extend(struct.unpack(f"<{size // 4}I", sector(number)))
        container = read(root[0], root[1])
        stream = b"".join(
            container[number * mini_size : (number + 1) * mini_size] for number in chain(first, mini_fat)
        )[:length]
    if len(stream) < length:
        raise SpreadsheetError("truncated spreadsheet")
    return stream


_BOF, _EOF, _CONTINUE, _BOUNDSHEET, _SST, _FILEPASS = 0x0809, 0x000A, 0x003C, 0x0085, 0x00FC, 0x002F
_LABELSST, _LABEL, _NUMBER, _RK, _MULRK, _FORMULA, _STRING = 0x00FD, 0x0204, 0x0203, 0x027E, 0x00BD, 0x0006, 0x0207
_BIFF8 = 0x0600


def _records(stream: bytes, start: int = 0) -> Iterator[tuple[int, bytes]]:
    position = start
    while position + 4 <= len(stream):
        record, length = struct.unpack_from("<HH", stream, position)
        body = stream[position + 4 : position + 4 + length]
        if len(body) < length:
            raise SpreadsheetError("truncated spreadsheet")
        yield record, body
        position += 4 + length
    raise SpreadsheetError("truncated spreadsheet")


def _rk(value: int) -> float:
    if value & 2:
        number = float(struct.unpack("<i", struct.pack("<I", value))[0] >> 2)
    else:
        number = struct.unpack("<d", struct.pack("<Q", (value & 0xFFFFFFFC) << 32))[0]
    return number / 100 if value & 1 else number


class _Chunks:
    """The text records of the shared strings (the first one and its CONTINUE ones), read as one flow where a string's
    characters may go on in the next record, which then starts with a new "high byte" flag."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks, self._index, self._offset = chunks, 0, 0

    def _more(self) -> bool:
        while self._index < len(self._chunks) and self._offset >= len(self._chunks[self._index]):
            self._index, self._offset = self._index + 1, 0
        return self._index < len(self._chunks)

    def take(self, count: int) -> bytes:
        """Bytes of the flow that are not characters: they run over a record's end with no flag."""
        out = b""
        while count > 0:
            if not self._more():
                raise SpreadsheetError("truncated spreadsheet")
            chunk = self._chunks[self._index]
            part = chunk[self._offset : self._offset + count]
            out, self._offset, count = out + part, self._offset + len(part), count - len(part)
        return out

    def characters(self, count: int, wide: bool) -> str:
        """`count` characters, in one byte each or two (`wide`); where they go on in the next record, that one starts
        with the flag that tells how they are written there."""
        out = []
        while count > 0:
            if self._index >= len(self._chunks):
                raise SpreadsheetError("truncated spreadsheet")
            chunk = self._chunks[self._index]
            if self._offset >= len(chunk):
                self._index, self._offset = self._index + 1, 0
                if self._index >= len(self._chunks) or not self._chunks[self._index]:
                    raise SpreadsheetError("truncated spreadsheet")
                wide, self._offset = bool(self._chunks[self._index][0] & 1), 1
                continue
            width = 2 if wide else 1
            fit = min(count, (len(chunk) - self._offset) // width)
            if fit == 0:
                raise SpreadsheetError("damaged spreadsheet: split character")
            raw = chunk[self._offset : self._offset + fit * width]
            out.append(raw.decode("utf-16-le" if wide else "latin-1"))
            self._offset += fit * width
            count -= fit
        return "".join(out)

    def string(self, length_size: int = 2) -> str:
        """An Unicode string of the file: its length, its flags, then what they say."""
        length = int.from_bytes(self.take(length_size), "little")
        flags = self.take(1)[0]
        runs = int.from_bytes(self.take(2), "little") if flags & 8 else 0
        extra = int.from_bytes(self.take(4), "little") if flags & 4 else 0
        text = self.characters(length, bool(flags & 1)) if length else ""
        self.take(runs * 4 + extra)
        return text


def _text_of(body: bytes, offset: int) -> str:
    """The Unicode string of a record's body (a LABEL or a STRING) that starts at `offset`."""
    reader = _Chunks([body[offset:]])
    return reader.string()


def read_xls(data: bytes) -> list[Sheet]:
    try:
        return _read_xls(data)
    except (struct.error, IndexError, UnicodeDecodeError) as err:
        raise SpreadsheetError(f"damaged spreadsheet: {err}") from err


def _read_xls(data: bytes) -> list[Sheet]:
    stream = _ole_stream(data, ("Workbook", "Book"))
    sheets: list[tuple[str, int]] = []
    shared: list[str] = []
    pending: list[bytes] = []
    records = _records(stream)
    first = next(records, None)
    if first is None or first[0] != _BOF or len(first[1]) < 4 or struct.unpack_from("<H", first[1], 0)[0] != _BIFF8:
        # Older versions (BIFF2 to BIFF5, Excel 95 and before) write the beginning of a workbook otherwise.
        raise SpreadsheetError("only Excel 97-2003 (BIFF8) .xls files are read")
    last = 0
    for record, body in records:
        if record == _EOF:
            break
        if record == _FILEPASS:
            raise SpreadsheetError("the spreadsheet is encrypted")
        if record == _CONTINUE and last == _SST:
            pending.append(body)
            continue
        last = record
        if record == _SST:
            pending = [body]
        elif record == _BOUNDSHEET:
            if len(body) < 8:
                raise SpreadsheetError("damaged spreadsheet")
            offset, kind = struct.unpack_from("<I", body, 0)[0], body[5]
            if kind == 0:
                sheets.append((_short_name(body), offset))
    if pending:
        shared = _shared_strings(pending)
    return [Sheet(name, _xls_rows(stream, offset, shared)) for name, offset in sheets]


def _short_name(body: bytes) -> str:
    length, flags = body[6], body[7]
    raw = body[8 : 8 + length * (2 if flags & 1 else 1)]
    return raw.decode("utf-16-le" if flags & 1 else "latin-1")


def _shared_strings(chunks: list[bytes]) -> list[str]:
    unique = struct.unpack_from("<I", chunks[0], 4)[0]
    if unique > MAX_CELLS:
        raise SpreadsheetError("the spreadsheet is too big")
    reader = _Chunks([chunks[0][8:], *chunks[1:]])
    return [reader.string() for _ in range(unique)]


def _xls_rows(stream: bytes, offset: int, shared: list[str]) -> list[list[Cell]]:
    grid, depth, formula = _Grid(), 0, None
    if offset >= len(stream):
        raise SpreadsheetError("truncated spreadsheet")
    for record, body in _records(stream, offset):
        if record == _BOF:
            depth += 1
        elif record == _EOF:
            depth -= 1
            if depth <= 0:
                return grid.rows()
        elif depth != 1:
            continue
        elif record == _STRING:
            # The text a formula gave, in the record that follows it.
            if formula is not None:
                grid.put(*formula, _text_of(body, 0))
            formula = None
        elif record == _MULRK and len(body) >= 6:
            row, first = struct.unpack_from("<HH", body, 0)
            for number in range((len(body) - 6) // 6):
                grid.put(row, first + number, _rk(struct.unpack_from("<I", body, 6 + number * 6)[0]))
        elif record in (_LABELSST, _LABEL, _NUMBER, _RK, _FORMULA) and len(body) >= 6:
            row, column = struct.unpack_from("<HH", body, 0)
            formula = None
            if record == _LABELSST:
                index = struct.unpack_from("<I", body, 6)[0]
                if index >= len(shared):
                    raise SpreadsheetError("damaged spreadsheet: unknown string")
                grid.put(row, column, shared[index])
            elif record == _LABEL:
                grid.put(row, column, _text_of(body, 6))
            elif record == _NUMBER:
                grid.put(row, column, struct.unpack_from("<d", body, 6)[0])
            elif record == _RK:
                grid.put(row, column, _rk(struct.unpack_from("<I", body, 6)[0]))
            elif body[12:14] != b"\xff\xff":
                grid.put(row, column, struct.unpack_from("<d", body, 6)[0])
            elif body[6] == 0:
                formula = (row, column)
    raise SpreadsheetError("truncated spreadsheet")  # (`_records` raises when the stream ends first)
