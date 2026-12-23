"""Pages of the JR East timetable website written for the tests: the real structure, with invented trains."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from custom_components.public_transport.providers import jreast
from custom_components.public_transport.providers.station_pages import Page

MONTH = "2701"
BY_NAME = {station.name: station for station in jreast.STATIONS if len(jreast._BY_NAME[station.name]) == 1}
LEGEND_MARKS = {"●": "当駅始発", "◆": "運転日注意", "■": "時刻変更"}


def url_of(page: Page, month: str = MONTH) -> str:
    """The address of a page of the website (the month is the timetable's)."""
    if page.direction == jreast.LIST:
        return f"{jreast.ADDRESS}/timetable/list{page.code}.html"
    if page.direction == jreast.TRAIN:
        folder, _, number = page.code.partition("-")
        return f"{jreast.ADDRESS}/{month}/train/{folder}/{number}.html"
    return f"{jreast.ADDRESS}/{month}/timetable/tt{page.code[:4]}/{page.code}{page.direction}.html"


@dataclass(frozen=True)
class Way:
    """A line and a direction at a station: a row of its index."""

    dd: str
    line: str
    towards: str


@dataclass(frozen=True)
class Train:
    """An invented train: its number, the days it runs on (the pages' kinds of day), its type and destination (as the
    names the legend explains), the marks of its departures, and where it is seen: (station, "H:MM", the way)."""

    number: str
    calls: tuple[tuple[str, str, Way], ...]
    destination: str
    kind: str = "普通"
    days: tuple[str, ...] = ("0", "1")
    marks: tuple[str, ...] = ()
    folder: str = "150"
    # What the page of the train says (when it is asked for): the stops in full, the days it runs.
    stops: tuple[tuple[str, str | None, str | None], ...] = ()
    runs_on: tuple[date, ...] = ()
    written: str = "平日運転"


def minute(clock: str) -> int:
    hours, minutes = (int(part) for part in clock.split(":"))
    return (hours + 24 if hours < jreast.FIRST_HOUR else hours) * 60 + minutes


def index_html(station: str, ways: list[Way], month: str = MONTH, days: str = "01") -> str:
    """The index of a station: a row for each line and direction, a page for each kind of day."""

    def link(way: Way, day: str) -> str:
        kind = "weekday" if day == "0" else "holiday"
        address = f"../{month}/timetable/tt{station}/{station}{way.dd}{day}.html"
        return f'<td class="{kind}"><a href="{address}" class="fortimeLink">日</a></td>\n'

    digital = f'<td class="weekday"><a href="../{month}/timetable-v/628d1.html">デジタル時刻表</a></td>'
    rows = "\n".join(
        f"<tr>\n<th>{way.line}</th>\n<td>{way.towards}</td>\n"
        + "".join(link(way, day) for day in days)
        + digital
        + "</tr>"
        for way in ways
    )
    return f"""<html><body><section><div class="rosentable l-compatible"><table class="result_02">
<thead><tr class="basicHeading"><th class="rosen">路線名</th></tr></thead><tbody>
{rows}
</tbody></table></div></section></body></html>"""


def _abbreviations(names: list[str], plain: str) -> dict[str, str]:
    """The abbreviation of each name on a page: the first name (or `plain`) is 無印, the others their first letters."""
    found: dict[str, str] = {}
    for name in names:
        if name in found:
            continue
        plain_one = name == plain or (plain == "" and "無印" not in found.values())
        found[name] = "無印" if plain_one else name[0]
        if list(found.values()).count(found[name]) > 1:
            found[name] = name[:2]
    return found


def timetable_html(  # noqa: PLR0913
    station_name: str,
    way: Way,
    rows: list[tuple[str, int, str, str, tuple[str, ...], str]],
    meanings: dict[str, str] | None = None,
    extra_attribute: str = "",
) -> str:
    """A timetable page: [number, minute of the service day, type, destination, marks, folder] for each departure."""
    types = _abbreviations([r[2] for r in rows], "普通")
    dests = _abbreviations([r[3] for r in rows], "")
    marks = {mark: (meanings or LEGEND_MARKS)[mark] for r in rows for mark in r[4]}
    items: dict[int, list[str]] = {}
    for number, at, kind, destination, mark, folder in sorted(rows, key=lambda r: r[1]):
        hour, minutes = divmod(at, 60)
        shown = f'<span class="sp">{minutes}</span>' if mark else f"{minutes}"
        link = f'<span class="minute">{shown}</span>'
        if number:
            link = f'<a href="../../train/{folder}/{number}.html" class="time_link_black">{link}</a>'
        attributes = f'data-train="{types[kind]}" data-dest="{dests[destination]}" data-misc="{",".join(mark)}"'
        items.setdefault(hour % 24, []).append(
            f"""<div class="timetable_time" {attributes}{extra_attribute}>
<span class="txt_black"><span class="train">{types[kind]}</span>{link}</span></div>"""
        )
    body = "\n".join(
        f'<tr id="time_{hour}">\n<td>{hour}時</td>\n<td>\n' + "\n".join(div) + "\n</td>\n</tr>"
        for hour, div in sorted(items.items(), key=lambda item: (item[0] < jreast.FIRST_HOUR, item[0]))
    )

    def legend(title: str, entries: dict[str, str]) -> str:
        spans = "".join(f"<span>{key}={value}</span>" for key, value in entries.items())
        return f"<dl><dt>{title}</dt><dd>{spans}</dd></dl>"

    return f"""<html><body><section>
<div class="timetable-daydetail-heading"><h2>{station_name}駅　{way.line} {way.towards}</h2></div>
<div class="timetable l-compatible"><table class="result_03"><tbody>
{body}
</tbody></table></div>
<!-- 凡例 -->
<div class="timetable-daydetail-legend">
{legend("列車種別・列車名", {a: n for n, a in types.items()})}
{legend("行き先・経由", {a: n for n, a in dests.items()})}
{legend("変更・注意マーク", marks) if marks else ""}
</div></section></body></html>"""


def train_html(
    number: str,
    kind: str,
    written: str,
    stops: tuple[tuple[str, str | None, str | None], ...],
    runs_on: tuple[date, ...],
) -> str:
    """The page of a train: the stops with their times (arrival, departure), and a calendar of the days it runs."""
    months: dict[tuple[int, int], set[int]] = {}
    for day in runs_on:
        months.setdefault((day.year, day.month), set()).add(day.day)
    calendar = ""
    for (year, month), days in sorted(months.items()):
        cells = "".join(
            f'<td class="{"ok" if d in days else "none"}"><span class="weekday">\n{d}\n</span></td>'
            for d in range(1, 32)
        )
        caption = f"<caption>{year}年{month}月</caption>"
        calendar += f'<table cellpadding="2" class="calendar-month">{caption}<tr>{cells}</tr></table>'
    rows = ""
    for station, arrival, departure in stops:
        times = "".join(
            f'<li><span class="time_normal">\n{clock} {label}\n</span></li>'
            for clock, label in ((arrival, "着"), (departure, "発"))
            if clock
        )
        rows += f"""<tr class="time"><th class="time"><a href="../../../timetable/list{station}.html">駅</a></th>
<td class="time"><ul>{times}</ul></td><td class="platform"></td></tr>
"""
    return f"""<html><body>
<section>{calendar}</section>
<table id="tbl_train" class="num_train_1"><tbody>
<tr class="train"><th>列車種別</th><td colspan="2">{kind}</td></tr>
<tr class="train"><th>列車番号</th><td colspan="2">{number}</td></tr>
<tr class="train"><th>運転日</th><td colspan="2"><ul><li>{written}</li></ul></td></tr>
<tr class="label"><th class="eki">駅名</th><th class="jikoku">時刻</th></tr>
{rows}<tr class="last"><th class="note">備考</th><td colspan="2" class="note"></td></tr>
</tbody></table></body></html>"""


@dataclass
class Site:
    """The pages the trains and the ways of some stations make: the indexes, the timetable pages and the pages of
    the trains that have their stops written."""

    trains: list[Train] = field(default_factory=list)
    ways: dict[str, list[Way]] = field(default_factory=dict)
    month: str = MONTH
    extra_attribute: str = ""

    def add(self, *trains: Train) -> Site:
        for train in trains:
            self.trains.append(train)
            for station, _, way in train.calls:
                known = self.ways.setdefault(station, [])
                if way not in known:
                    known.append(way)
        return self

    def rows(self, station: str, way: Way, day: str) -> list[tuple[str, int, str, str, tuple[str, ...], str]]:
        return [
            (train.number, minute(at), train.kind, train.destination, train.marks, train.folder)
            for train in self.trains
            if day in train.days
            for where, at, found in train.calls
            if (where, found) == (station, way)
        ]

    def pages(self) -> dict[Page, str]:
        pages: dict[Page, str] = {}
        names = {s.id: s.name for s in jreast.STATIONS}
        for station, ways in self.ways.items():
            pages[Page(station, jreast.LIST)] = index_html(station, sorted(ways, key=lambda w: w.dd), self.month)
            for way in ways:
                for day in "01":
                    rows = self.rows(station, way, day)
                    if rows:
                        pages[Page(station + way.dd, day)] = timetable_html(
                            names[station], way, rows, extra_attribute=self.extra_attribute
                        )
        for train in self.trains:
            if train.stops:
                pages[Page(f"{train.folder}-{train.number}", jreast.TRAIN)] = train_html(
                    train.number, train.kind, train.written, train.stops, train.runs_on
                )
        return pages


def clock_after(start: date, days: int) -> date:
    return start + timedelta(days=days)
