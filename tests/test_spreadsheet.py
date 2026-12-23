"""The readers of `.xlsx` and `.xls` files, tried on files written by the tests (`tests/spreadsheets.py`)."""

from __future__ import annotations

import zipfile

import pytest

from custom_components.public_transport.providers import spreadsheet
from custom_components.public_transport.providers.spreadsheet import SpreadsheetError, open_workbook

from .spreadsheets import Phonetic, write_xls, write_xlsx

ROWS = [
    ["始発", None, "行先", 0.25, 12],
    [],
    [None, "発", 1.5, 0.0004629629629629629],
    ["天神", "着", None, None, None, "last"],
]
EXPECTED = [
    ["始発", None, "行先", 0.25, 12.0],
    [],
    [None, "発", 1.5, 0.0004629629629629629],
    ["天神", "着", None, None, None, "last"],
]


def test_xlsx_cells_and_sheets() -> None:
    sheets = open_workbook(write_xlsx({"(平日　姪浜方面)": ROWS, "b": [["x"]]}))
    assert [s.name for s in sheets] == ["(平日　姪浜方面)", "b"]
    assert sheets[0].rows == EXPECTED
    assert sheets[1].rows == [["x"]]


def test_xlsx_inline_strings_and_rows_with_no_number() -> None:
    sheet = open_workbook(write_xlsx({"a": ROWS}, inline=True, skip_rows=True))[0]
    # Without the row numbers the rows follow each other: the empty one is gone.
    assert [row for row in sheet.rows if row] == [row for row in EXPECTED if row]


def test_xlsx_text_has_no_phonetic_guide() -> None:
    """A text with its reading written above it (rPh) is the text alone."""
    sheet = open_workbook(write_xlsx({"a": [[Phonetic("博多", "ハカタ"), "博多ハカタ"]]}))[0]
    assert sheet.rows == [["博多", "博多ハカタ"]]


@pytest.mark.parametrize(
    "data",
    [b"", b"just text", b"PK\x03\x04 not really a zip", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600],
)
def test_other_files_are_refused(data: bytes) -> None:
    with pytest.raises(SpreadsheetError):
        open_workbook(data)


def test_a_zip_that_is_no_spreadsheet_is_refused(tmp_path) -> None:
    path = tmp_path / "other.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("hello.txt", "hi")
    with pytest.raises(SpreadsheetError, match=r"no xl/workbook\.xml"):
        open_workbook(path.read_bytes())


def test_xlsx_truncated_is_refused() -> None:
    data = write_xlsx({"a": ROWS})
    with pytest.raises(SpreadsheetError):
        open_workbook(data[: len(data) // 2])


def test_xlsx_with_a_document_type_is_refused() -> None:
    """No entity is ever read: a part that declares any is refused whatever the parser would do with it."""
    data = write_xlsx({"a": [["x"]]})
    from io import BytesIO

    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            body = source.read(info)
            if info.filename == "xl/sharedStrings.xml":
                body = b'<!DOCTYPE sst [<!ENTITY a "aaaa">]>' + body
            target.writestr(info, body)
    with pytest.raises(SpreadsheetError, match="document type"):
        open_workbook(out.getvalue())


def test_xlsx_too_big_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(spreadsheet, "MAX_FILE", 200)
    with pytest.raises(SpreadsheetError, match="too big"):
        open_workbook(write_xlsx({"a": ROWS}))


def test_xls_cells_and_sheets() -> None:
    sheets = open_workbook(write_xls({"(平日　姪浜方面)": ROWS, "b": [["x", 3]]}))
    assert [s.name for s in sheets] == ["(平日　姪浜方面)", "b"]
    assert sheets[0].rows == EXPECTED
    assert sheets[1].rows == [["x", 3.0]]
    assert sheets[0].rows[0][2] == "行先"


def test_xls_shared_strings_go_on_in_continue_records() -> None:
    """A text cut by the end of a record goes on in the next one, which starts with how its characters are written
    (a Japanese text may go on in single bytes there, an English one the other way)."""
    texts = [f"駅{i:03d}" + "あ" * (i % 7) + "abc" * (i % 3) for i in range(300)] + ["x" * 90 + "駅" * 40, "end"]
    rows = [[text] for text in texts]
    for limit in (40, 101, 333, 8000):
        sheet = open_workbook(write_xls({"s": rows}, sst_limit=limit))[0]
        assert [row[0] for row in sheet.rows] == texts, limit


def test_xls_numbers_in_every_form() -> None:
    rows = [[0.5, 3, 12.25, -7, 0.01, 1234567.0], [1, 2, 3, 4, 5], [0.2291666666666667]]
    plain = [[float(v) for v in row] for row in rows]
    for options in ({}, {"rk": True}, {"mulrk": True}, {"formulas": True}):
        assert open_workbook(write_xls({"n": rows}, **options))[0].rows == plain, options


def test_xls_formula_with_a_text() -> None:
    sheet = open_workbook(write_xls({"f": [["博多", 1.5, "着"]]}, formulas=True))[0]
    assert sheet.rows == [["博多", 1.5, "着"]]


def test_xls_small_stream_in_the_mini_stream() -> None:
    sheet = open_workbook(write_xls({"s": [["a", 1.0]]}, mini=True))[0]
    assert sheet.rows == [["a", 1.0]]


def test_xls_truncated_is_refused() -> None:
    data = write_xls({"a": ROWS})
    for size in (100, 600, len(data) // 2, len(data) - 700):
        with pytest.raises(SpreadsheetError):
            open_workbook(data[:size])


def test_xls_of_another_version_or_encrypted_is_refused() -> None:
    with pytest.raises(SpreadsheetError, match="BIFF8"):
        open_workbook(write_xls({"a": ROWS}, biff=0x0500))
    with pytest.raises(SpreadsheetError, match="encrypted"):
        open_workbook(write_xls({"a": ROWS}, encrypted=True))
