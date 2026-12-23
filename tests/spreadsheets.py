"""Spreadsheets written for the tests, byte by byte: a small `.xlsx` writer, and a `.xls` writer (BIFF8 in an OLE2
container), so that the readers are tried on files that hold only what the tests put in them."""

from __future__ import annotations

import io
import struct
import zipfile
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape

Row = list[Any]


@dataclass(frozen=True)
class Phonetic:
    """A text with the reading written above it (the `rPh` run of a shared string): only the text is the cell's."""

    text: str
    guide: str


def _letters(column: int) -> str:
    out = ""
    column += 1
    while column:
        column, rest = divmod(column - 1, 26)
        out = chr(65 + rest) + out
    return out


# ── .xlsx ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def write_xlsx(sheets: dict[str, list[Row]], *, inline: bool = False, skip_rows: bool = False) -> bytes:
    """A workbook of sheets (rows of str, float, int, `Phonetic`, None). `inline` writes the texts in the cells;
    `skip_rows` leaves out the `r` of the rows (they follow each other, empty rows included only by their number)."""
    shared: list[str] = []
    shared_xml: list[str] = []

    def string(value: str | Phonetic) -> int:
        text = value.text if isinstance(value, Phonetic) else value
        shared.append(text)
        if isinstance(value, Phonetic):
            shared_xml.append(
                f"<si><r><t>{escape(text[:1])}</t></r><r><t>{escape(text[1:])}</t></r>"
                f"<rPh sb='0' eb='1'><t>{escape(value.guide)}</t></rPh></si>"
            )
        else:
            shared_xml.append(f"<si><t>{escape(text)}</t></si>")
        return len(shared) - 1

    sheet_xml = []
    for rows in sheets.values():
        body = []
        for number, row in enumerate(rows):
            cells = []
            for column, value in enumerate(row):
                ref = f"{_letters(column)}{number + 1}"
                if value is None:
                    continue
                if isinstance(value, bool):
                    cells.append(f'<c r="{ref}" t="b"><v>{int(value)}</v></c>')
                elif isinstance(value, (int, float)):
                    cells.append(f'<c r="{ref}"><v>{value!r}</v></c>')
                elif inline and isinstance(value, str):
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
                else:
                    cells.append(f'<c r="{ref}" t="s"><v>{string(value)}</v></c>')
            if cells:
                attribute = "" if skip_rows else f' r="{number + 1}"'
                body.append(f"<row{attribute}>{''.join(cells)}</row>")
        sheet_xml.append(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{''.join(body)}</sheetData></worksheet>"
        )
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    names = "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheets, 1))
    files = {
        "xl/workbook.xml": f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>{names}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(sheets) + 1)
            )
            + "</Relationships>"
        ),
        "xl/sharedStrings.xml": f'<sst xmlns="{main}">{"".join(shared_xml)}</sst>',
    }
    for i, xml in enumerate(sheet_xml, 1):
        files[f"xl/worksheets/sheet{i}.xml"] = xml
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return out.getvalue()


# ── .xls ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
# ── .xls ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _record(kind: int, body: bytes = b"") -> bytes:
    return struct.pack("<HH", kind, len(body)) + body


def _ustring(text: str, *, length_size: int = 2, wide: bool | None = None) -> bytes:
    """A string of the file with its length and its flags (compressed when every character fits in a byte)."""
    wide = any(ord(c) > 255 for c in text) if wide is None else wide
    chars = text.encode("utf-16-le" if wide else "latin-1")
    return len(text).to_bytes(length_size, "little") + bytes([1 if wide else 0]) + chars


def _rk(value: float) -> int | None:
    """The 30-bit form of a number, when it has one (an integer, or hundredths), else None."""
    for scale, flag in ((1, 0), (100, 1)):
        scaled = round(value * scale)
        if abs(scaled - value * scale) < 1e-9 and -(1 << 29) <= scaled < (1 << 29):
            return ((scaled << 2) & 0xFFFFFFFF) | 2 | flag
    return None


def _shared_records(texts: list[str], limit: int) -> list[bytes]:
    """The SST record and the CONTINUE ones that carry the rest when a record would pass `limit` bytes: a string whose
    characters are cut starts again in the next record with its flag (rewritten as one byte each where it can be)."""
    chunks: list[bytearray] = [bytearray()]

    def room() -> int:
        return limit - len(chunks[-1])

    for text in texts:
        wide = any(ord(c) > 255 for c in text)
        if room() < 5:  # the header and a character
            chunks.append(bytearray())
        chunks[-1] += struct.pack("<HB", len(text), 1 if wide else 0)
        rest = text
        while rest:
            fit = min(len(rest), room() // (2 if wide else 1))
            chunks[-1] += rest[:fit].encode("utf-16-le" if wide else "latin-1")
            rest = rest[fit:]
            if rest:
                wide = any(ord(c) > 255 for c in rest)
                chunks.append(bytearray([1 if wide else 0]))
    first = struct.pack("<II", len(texts), len(texts)) + bytes(chunks[0])
    return [_record(0x00FC, first)] + [_record(0x003C, bytes(chunk)) for chunk in chunks[1:]]


def write_xls(
    sheets: dict[str, list[Row]],
    *,
    sst_limit: int = 8000,
    rk: bool = False,
    mulrk: bool = False,
    formulas: bool = False,
    mini: bool = False,
    biff: int = 0x0600,
    encrypted: bool = False,
) -> bytes:
    """A workbook (BIFF8 in an OLE2 container) of sheets of rows of str, float, int and None. `sst_limit` is the size of
    the record of the shared strings (smaller: CONTINUE records), `rk` writes whole numbers (and hundredths) as RK
    cells, `mulrk` writes a run of them as one MULRK, `formulas` writes numbers as formulas with a cached value (and
    texts as formulas with a STRING record), `mini` keeps the stream out of the regular sectors (it must be small)."""
    shared: dict[str, int] = {}
    for rows in sheets.values():
        for row in rows:
            for value in row:
                if isinstance(value, str) and not formulas:
                    shared.setdefault(value, len(shared))
    sheet_streams = []
    for rows in sheets.values():
        body = b"".join(_cells(number, row, shared, rk, mulrk, formulas) for number, row in enumerate(rows))
        sheet_streams.append(_record(0x0809, struct.pack("<HHHHII", biff, 0x0010, 0x0DBB, 0x07CC, 0, 6)) + body)
        sheet_streams[-1] += _record(0x000A)
    bof = _record(0x0809, struct.pack("<HHHHII", biff, 0x0005, 0x0DBB, 0x07CC, 0, 6))
    sst = b"".join(_shared_records(list(shared), sst_limit)) if shared else b""
    extra = _record(0x002F, b"\x01\x00") if encrypted else b""
    names = [_record(0x0085, struct.pack("<IBB", 0, 0, 0) + _sheet_name(name)) for name in sheets]
    head = bof + extra + b"".join(names) + sst + _record(0x000A)
    offset, patched = len(head), b""
    for name, stream in zip(sheets, sheet_streams, strict=True):
        patched += _record(0x0085, struct.pack("<IBB", offset, 0, 0) + _sheet_name(name))
        offset += len(stream)
    head = bof + extra + patched + sst + _record(0x000A)
    return _ole(head + b"".join(sheet_streams), mini=mini)


def _sheet_name(name: str) -> bytes:
    wide = any(ord(c) > 255 for c in name)
    return bytes([len(name), 1 if wide else 0]) + name.encode("utf-16-le" if wide else "latin-1")


def _cells(number: int, row: Row, shared: dict[str, int], rk: bool, mulrk: bool, formulas: bool) -> bytes:
    out = b""
    column = 0
    while column < len(row):
        value = row[column]
        if value is None:
            column += 1
            continue
        if isinstance(value, str):
            if formulas:
                out += _record(0x0006, struct.pack("<HHH", number, column, 0) + b"\x00" * 6 + b"\xff\xff" + b"\x00" * 6)
                out += _record(0x0207, _ustring(value))
            else:
                out += _record(0x00FD, struct.pack("<HHHI", number, column, 0, shared[value]))
            column += 1
            continue
        packed = _rk(float(value)) if rk or mulrk else None
        if mulrk and packed is not None:
            run = []
            while column + len(run) < len(row) and isinstance(row[column + len(run)], (int, float)):
                encoded = _rk(float(row[column + len(run)]))
                if encoded is None:
                    break
                run.append(encoded)
            if len(run) > 1:
                body = struct.pack("<HH", number, column) + b"".join(struct.pack("<HI", 0, v) for v in run)
                out += _record(0x00BD, body + struct.pack("<H", column + len(run) - 1))
                column += len(run)
                continue
        if rk and packed is not None:
            out += _record(0x027E, struct.pack("<HHHI", number, column, 0, packed))
        elif formulas:
            out += _record(0x0006, struct.pack("<HHHd", number, column, 0, float(value)) + b"\x00\x00\x00\x00\x00\x00")
        else:
            out += _record(0x0203, struct.pack("<HHHd", number, column, 0, float(value)))
        column += 1
    return out


def _ole(stream: bytes, *, mini: bool) -> bytes:
    """An OLE2 compound file holding a single stream, `Workbook`."""
    sector = 512
    if not mini:
        stream += b"\x00" * max(0, 4096 - len(stream))
    elif len(stream) >= 4096:
        raise ValueError("a stream of the mini stream is shorter than 4096 bytes")

    def pad(data: bytes, size: int) -> bytes:
        return data + b"\x00" * (-len(data) % size)

    def entry(name: str, kind: int, child: int, start: int, size: int) -> bytes:
        raw = name.encode("utf-16-le")
        return (
            raw.ljust(64, b"\x00")
            + struct.pack("<HBBIII", len(raw) + 2 if name else 0, kind, 1, 0xFFFFFFFF, 0xFFFFFFFF, child)
            + b"\x00" * 16
            + struct.pack("<IQQIQ", 0, 0, 0, start, size)
        )

    data = pad(stream if not mini else b"", sector)
    data_sectors = len(data) // sector
    mini_data = pad(stream, 64) if mini else b""
    container = pad(mini_data, sector)
    layout: list[bytes] = []  # sectors after the stream's: container, mini FAT, directory
    free = 0xFFFFFFFF
    # Sector numbers: data first, then (mini) the container of the mini stream, the mini FAT, the directory, the FAT.
    next_sector = data_sectors
    container_start = next_sector if mini else 0xFFFFFFFE
    next_sector += len(container) // sector
    mini_fat_start = next_sector if mini else 0xFFFFFFFE
    next_sector += 1 if mini else 0
    directory_start = next_sector
    next_sector += 1
    fat_count = 1
    while (next_sector + fat_count) > fat_count * (sector // 4):
        fat_count += 1
    fat_start = next_sector
    total = next_sector + fat_count
    fat = [free] * (fat_count * (sector // 4))

    def chain(first: int, count: int) -> None:
        for i in range(count):
            fat[first + i] = first + i + 1 if i < count - 1 else 0xFFFFFFFE

    if data_sectors:
        chain(0, data_sectors)
    if mini:
        chain(container_start, len(container) // sector)
        mini_fat = [free] * (sector // 4)
        count = len(mini_data) // 64
        for i in range(count):
            mini_fat[i] = i + 1 if i < count - 1 else 0xFFFFFFFE
        fat[mini_fat_start] = 0xFFFFFFFE
        layout.append(container)
        layout.append(struct.pack(f"<{sector // 4}I", *mini_fat))
    fat[directory_start] = 0xFFFFFFFE
    for i in range(fat_count):
        fat[fat_start + i] = 0xFFFFFFFD
    root = entry("Root Entry", 5, 1, container_start if mini else 0xFFFFFFFE, len(mini_data) if mini else 0)
    book = entry("Workbook", 2, 0xFFFFFFFF, 0, len(stream))
    free_entry = entry("", 0, 0xFFFFFFFF, 0, 0)
    layout.append(root + book + free_entry + free_entry)
    layout.append(struct.pack(f"<{len(fat)}I", *fat))
    difat = [fat_start + i for i in range(fat_count)] + [free] * (109 - fat_count)
    header = (
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        + b"\x00" * 16
        + struct.pack("<HHHHH", 0x003E, 0x0003, 0xFFFE, 9, 6)
        + b"\x00" * 6
        + struct.pack(
            "<IIIIIIIII", 0, fat_count, directory_start, 0, 4096, mini_fat_start, 1 if mini else 0, 0xFFFFFFFE, 0
        )
        + struct.pack("<109I", *difat)
    )
    assert len(header) == 512, len(header)
    assert total == data_sectors + sum(len(x) for x in layout) // sector
    return header + data + b"".join(layout)
