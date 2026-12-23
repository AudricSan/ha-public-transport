"""Pages of the Osaka Metro timetable website written for the tests: the real structure, with invented trains."""

from __future__ import annotations

from dataclasses import dataclass, field

from custom_components.public_transport.providers import osaka_metro
from custom_components.public_transport.providers.station_pages import Page

from . import gtfs_data as data

ZONE = "Asia/Tokyo"
REVISION = "2025年10月14日現在"
BY_NAME = {station.name: station for station in osaka_metro.STATIONS}
LINE = next(line for line in osaka_metro.LINES if line.id == "10")
# Both kinds of day, so that a test does not depend on the day it runs.
BOTH = ("weekday", "holiday")


def url_of(page: Page) -> str:
    return osaka_metro.OsakaMetroProvider.__new__(osaka_metro.OsakaMetroProvider).page_url(page)


def clock(minutes: float) -> int:
    """The minute of the service day `minutes` from now in Tokyo (hours 0 to 3 are 24 to 27)."""
    hms = data.gtfs_time(minutes, ZONE)
    return (int(hms[:2]) % 24 + (24 if int(hms[:2]) % 24 < 4 else 0)) * 60 + int(hms[3:5])


def page_of(line_id: str, name: str, way: str) -> Page:
    """The page of a station of a line toward the end of its list ("1") or the beginning ("2")."""
    stop = next(stop for stop in _line(line_id).stops if stop.station == BY_NAME[name].id)
    return Page(stop.code, stop.down if way == "1" else stop.up)


def _line(line_id: str):
    return next(line for line in osaka_metro.LINES if line.id == line_id)


def html(rows: dict[str, list[tuple[int, str]]], plain: str, revision: str = REVISION) -> str:
    """A page: for each kind of day, the departures (minute of the service day, destination); the destination `plain`
    is the unmarked one, the others have the first letter of their name as their mark."""
    marks = {plain: ""}
    for destinations in rows.values():
        for _, destination in destinations:
            letters = [destination[:size] for size in range(1, len(destination) + 1)]
            marks.setdefault(destination, next(m for m in letters if m not in marks.values()))
    legend = "\n".join(
        f'<div class="hanrei">{mark or "無印"}…{destination}行</div>' for destination, mark in marks.items()
    )
    sections = ""
    for name, departures in rows.items():
        by_hour: dict[int, list[str]] = {}
        for minute, destination in sorted(departures):
            hour = minute // 60 % 24
            cell = f"<td>\n{marks[destination] or '　'}<br>\n{minute % 60:02d}\n</td>"
            by_hour.setdefault(hour, []).append(cell)
        table = ""
        for hour, cells in by_hour.items():
            lines = [cells[i : i + 7] + ["<td></td>"] * (7 - len(cells[i : i + 7])) for i in range(0, len(cells), 7)]
            for number, line in enumerate(lines):
                head = f'<td rowspan="{len(lines)}" class="time">\n{hour}\n</td>' if number == 0 else ""
                kind = ' class="time_top"' if number == 0 else ""
                table += f"<tr{kind}>{head}{''.join(line)}</tr>\n"
        head = f'<div class="timetable_area" id="{name}"><div>{revision}</div><table><tr><th>時</th></tr>\n'
        sections += f"{head}{table}</table></div>\n"
    return f'<html><body><div class="section text">{sections}</div><h2 id="hanrei">【凡例】</h2>{legend}</body></html>'


@dataclass(frozen=True)
class Run:
    """An invented train on a line: the stations it is seen at (names, with the time of its departure in minutes of the
    service day), the way, and where it goes."""

    line: str
    way: str
    calls: tuple[tuple[str, int], ...]
    destination: str
    days: tuple[str, ...] = BOTH


@dataclass
class Site:
    """The pages that were written, by page."""

    rows: dict[Page, dict[str, list[tuple[int, str]]]] = field(default_factory=dict)
    plain: dict[Page, str] = field(default_factory=dict)

    def add(self, *runs: Run) -> Site:
        for run in runs:
            for name, minute in run.calls:
                page = page_of(run.line, name, run.way)
                for day in run.days:
                    self.rows.setdefault(page, {"weekday": [], "holiday": []})[day].append((minute, run.destination))
                self.plain.setdefault(page, run.destination)
        return self

    def html(self, page: Page, revision: str = REVISION) -> str:
        return html(self.rows[page], self.plain[page], revision)


def pages_written(site: Site | None) -> dict[Page, str]:
    return {page: site.html(page) for page in (site.rows if site else {})}


def mock_site(aioclient_mock, site: Site | None = None, overrides: dict[Page, dict] | None = None) -> None:
    """Every page of the network answers (a page with no train shows one invented train), so that a page read by mistake
    does not fail the test by itself: the requests are what tests look at. `overrides` are other answers."""
    for page, answer in (overrides or {}).items():
        aioclient_mock.get(url_of(page), **answer)
    pages = pages_written(site)
    for line in osaka_metro.LINES:
        for stop in line.stops:
            for digit in (stop.up, stop.down):
                page = Page(stop.code, digit)
                if digit and page not in pages:
                    pages[page] = html({"weekday": [(8 * 60, "なかもず")], "holiday": []}, "なかもず")
    for page, text in pages.items():
        if page not in (overrides or {}):
            aioclient_mock.get(url_of(page), text=text)
