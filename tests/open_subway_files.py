"""Timetable files of the subways of Fukuoka and Nagoya written for the tests, as the operators lay them out, with
invented trains: no real timetable is in the repository."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from .spreadsheets import write_xls, write_xlsx

Row = list[Any]
# The name of a sheet: the kind of day, an ideographic space (U+3000), and where the trains go.
DAY_SHEETS = {"weekday": "平日", "saturday": "土曜", "sunday": "休日"}


def fraction(text: str) -> float:
    """A time "H:MM" or "H:MM:SS" as a fraction of the day (past 24 h it is more than 1)."""
    parts = [int(p) for p in text.split(":")]
    parts += [0] * (3 - len(parts))
    return (parts[0] * 3600 + parts[1] * 60 + parts[2]) / 86400


# ── Fukuoka ───────────────────────────────────────────────────────────────────────────────────────────────────────────
# The rows of a sheet of the Kuko and Hakozaki lines, in the order of the trains' run: (key, label, 発 or 着). A key
# with a colon is a station that two rows have (Nakasu-Kawabata: the Hakozaki branch, the airport branch, the trunk).
WEST = [
    *((s, s, "発") for s in ("貝塚", "箱崎九大前", "箱崎宮前", "馬出九大病院前", "千代県庁口", "呉服町")),
    ("中洲川端:h", "中洲川端", "着"),
    *((s, s, "発") for s in ("福岡空港", "東比恵", "博多", "祇園")),
    ("中洲川端:a", "中洲川端", "着"),
    ("中洲川端", "中洲川端", "発"),
    *((s, s, "発") for s in ("天神", "赤坂", "大濠公園", "唐人町", "西新", "藤崎", "室見")),
    ("姪浜", "姪浜", "着"),
]
EAST = [
    *((s, s, "発") for s in ("姪浜", "室見", "藤崎", "西新", "唐人町", "大濠公園", "赤坂", "天神")),
    ("中洲川端:a", "中洲川端", "着"),
    ("中洲川端", "中洲川端", "発"),
    *((s, s, "発") for s in ("祇園", "博多", "東比恵")),
    ("福岡空港", "福岡空港", "着"),
    ("中洲川端:h", "中洲川端", "発"),
    *((s, s, "発") for s in ("呉服町", "千代県庁口", "馬出九大病院前", "箱崎宮前", "箱崎九大前")),
    ("貝塚", "貝塚", "着"),
]
# The Nanakuma line, toward Hashimoto and toward Hakata (the second names some stations as the files do).
NANAKUMA_WEST = [
    *((s, s, "発") for s in ("博多", "櫛田神社前", "天神南", "渡辺通", "薬院", "薬院大通", "桜坂", "六本松")),
    *((s, s, "発") for s in ("別府", "茶山", "金山", "七隈", "福大前", "梅林", "野芥", "賀茂", "次郎丸")),
    ("橋本", "橋本", "着"),
]
NANAKUMA_EAST = [
    ("橋本", "橋本(福岡県)", "発"),
    ("次郎丸", "次郎丸", "発"),
    ("賀茂", "賀茂", "発"),
    ("野芥", "野芥", "発"),
    ("梅林", "梅林(福岡県)", "発"),
    ("福大前", "福大前", "発"),
    ("七隈", "七隈", "発"),
    ("金山", "金山(福岡県)", "発"),
    ("茶山", "茶山(福岡県)", "発"),
    ("別府", "別府(福岡県)", "発"),
    *((s, s, "発") for s in ("六本松", "桜坂", "薬院大通", "薬院", "渡辺通", "天神南", "櫛田神社前")),
    ("博多", "博多ハカタ", "着"),
]
# A train: where it starts, where it goes, the through-service mark, and its times by station key.
Train = tuple[str, str, int | None, dict[str, str]]


def ladder(layout: list[tuple[str, str, str]], blocks: list[list[Train]], title: str) -> list[Row]:
    """The rows of a sheet: each block has its three heading rows and a row for each station, a column for each train
    from the third column on, and two blank rows; the last row repeats the sheet's name."""
    rows: list[Row] = []
    for trains in blocks:
        rows.append(["始発", None, *(origin for origin, _, _, _ in trains)])
        rows.append(["行先", None, *(dest for _, dest, _, _ in trains)])
        rows.append(["乗り入れ", None, *(through for _, _, through, _ in trains)])
        for key, label, kind in layout:
            rows.append([label, kind, *(fraction(times[key]) if key in times else None for _, _, _, times in trains)])
        rows += [[], []]
    rows[-1] = [title]
    return rows


def kuko_file(west: dict[str, list[list[Train]]], east: dict[str, list[list[Train]]] | None = None) -> bytes:
    """The file of the Kuko and Hakozaki lines (a `.xls`) from the blocks of trains of each kind of day, going west
    (toward Meinohama) and, when given, east."""
    sheets: dict[str, list[Row]] = {}
    for day, blocks in west.items():
        sheets[f"({DAY_SHEETS[day]}　姪浜方面)"] = ladder(WEST, blocks, "(土休　姪浜方面)")
    for day, blocks in (east or {}).items():
        sheets[f"({DAY_SHEETS[day]}　空港貝塚方面)"] = ladder(EAST, blocks, "(土休　空港貝塚方面)")
    return write_xls(sheets)


def nanakuma_file(west: dict[str, list[list[Train]]], east: dict[str, list[list[Train]]] | None = None) -> bytes:
    sheets: dict[str, list[Row]] = {}
    for day, blocks in west.items():
        sheets[f"({DAY_SHEETS[day]}　橋本方面)"] = ladder(NANAKUMA_WEST, blocks, "(土休　橋本方面)")
    for day, blocks in (east or {}).items():
        sheets[f"({DAY_SHEETS[day]}　博多方面)"] = ladder(NANAKUMA_EAST, blocks, "(土休　博多方面)")
    return write_xlsx(sheets)


# ── Nagoya ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def fullwidth(text: str) -> str:
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in text)


def nagoya_sheet(
    line: str,
    station: str,
    toward: str,
    weekday: list[tuple[str, str]],
    holiday: list[tuple[str, str]] | None = None,
    legend: str = "",
    per_row: int = 3,
) -> list[Row]:
    """A sheet of a station as the city lays it out: the line and the title on the first row, the kinds of day on the
    third, then for each hour a row with the hour (0 to 3 are after midnight) and pairs of a mark and a minute that goes
    on, with no hour, in the next row when it has more than `per_row` pairs; the remarks below. The departures are
    ("H:MM", mark); the left block is the weekdays, the right one the Saturdays, Sundays and holidays."""
    left, right = 1, 49
    rows: list[Row] = [
        [None, line] + [None] * 9 + [f"{station}駅 （{toward}）"],
        [],
        [None, "平日"] + [None] * 47 + ["土曜・日曜・休日"],
    ]
    by_hour: dict[int, dict[int, list[tuple[str, str]]]] = {}
    for block, items in ((left, weekday), (right, holiday if holiday is not None else weekday)):
        for text, mark in items:
            hour, minute = text.split(":")
            by_hour.setdefault(int(hour) % 24, {}).setdefault(block, []).append((minute, mark))
    for hour in [*range(4, 24), 0, 1, 2, 3]:
        chunks = {
            block: [pairs[i : i + per_row] for i in range(0, len(pairs), per_row)] or [[]]
            for block, pairs in by_hour.get(hour, {}).items()
        }
        for number in range(max((len(c) for c in chunks.values()), default=1)):
            row: Row = [None] * 100
            for block, pieces in chunks.items():
                if number < len(pieces):
                    for index, (minute, mark) in enumerate(pieces[number]):
                        row[block + 3 + 3 * index] = minute
                        row[block + 2 + 3 * index] = mark or None
            for block in (left, right):
                if number == 0:
                    row[block] = float(hour)
            rows.append(row[: max(i for i, v in enumerate(row) if v is not None) + 1])
    rows.append([None, "備考", legend or None])
    rows.append([])
    rows.append(["この時刻表は古紙パルプを含む再生紙を使用しています。"])
    return rows


def station_file(sheets: dict[str, list[Row]]) -> bytes:
    return write_xlsx(sheets)


def line_zip(
    letter: str, stations: list[tuple[int, str, dict[str, list[Row]]]], *, utf8: bool = False, folder: str = "線"
) -> bytes:
    """A line's ZIP: a spreadsheet for each station, named with the station's code and the beginning of its name, in
    Shift-JIS as the city's are (so that the trailing byte of 表 is a backslash), or flagged UTF-8 with `utf8`."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for code, name, sheets in stations:
            text = f"{folder}/ポケット時刻表_平日・土休日{fullwidth(f'{letter}{code:02d}')}{name[:3]}.xlsx"
            if utf8:
                archive.writestr(text, station_file(sheets))
            else:
                info = _Shift(text.encode("cp932").decode("cp437"))
                archive.writestr(info, station_file(sheets))
    return out.getvalue()


class _Shift(zipfile.ZipInfo):
    """A file whose name is stored as the bytes it is written in (the archive does not say they are UTF-8)."""

    def _encodeFilenameFlags(self) -> tuple[bytes, int]:  # noqa: N802 — the name zipfile gives it
        return self.orig_filename.encode("cp437"), self.flag_bits & ~0x800


def package(resources: list[tuple[str, str, str]]) -> bytes:
    """The answer of the catalogue for the dataset: (name, url, last_modified) of each resource."""
    return json.dumps(
        {
            "success": True,
            "result": {
                "resources": [
                    {"name": name, "format": "ZIP", "url": url, "created": modified, "last_modified": modified}
                    for name, url, modified in resources
                ]
            },
        }
    ).encode()
