"""The Kobe Municipal Subway (神戸市営地下鉄) from the timetable pages of the Transportation Bureau's website.

The City of Kobe publishes no open data of its timetables, only the pages of kotsu.city.kobe.lg.jp: each installation
reads, for its own private use, the pages of the stations it needs (`providers/station_pages.py` does the reading,
politely). A station has one page (`/subway/timetable1/<station>/`) for both directions: a tab for each direction
(`谷上方面行`, `三宮・名谷・西神中央方面行`), and in it a table for the weekdays (平日) and one for the Saturdays,
Sundays and holidays (土日・祝日): an hour, then the minutes of the departures, a mark glued to some of them (`▼13`).
Under the tables of a direction a legend says what the marks of that direction are
(`▼：名谷行 無印：西神中央行`): it is read for each direction of each page, and no mark means anything before it says
so. The pages show no train number: the trains are made of the departures at the stations of a line by
`train_join.py`, which joins them where it is sure.

- Which way a tab is: from the stations its label names, against the place of the station of the page on its line
  (a label naming stations before it is toward the beginning of the line, after it toward the end), never from the
  place of the tab. A label that does not tell is a page that cannot be read.
- A train does not go further than its destination: a train marked `名谷行` ends at Myodani, and is not joined to
  what leaves Myodani (the joining keeps it at its destination).
- A journey reads the pages of the stations along the way from the departure to the arrival (the joining needs the
  stations between), changes included; the other stations are not read. A page holds both directions, so the arrival
  at the end of a line needs no other page.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import partial
from html import unescape
from typing import Any, ClassVar

from . import kobe_subway_data
from .gtfs import GtfsNetwork
from .gtfs_build import ROUTE_METRO, PageLine, PageStation, PageStop, PageTrip
from .station_pages import Page, PageData, StationPagesProvider
from .train_join import Node, trips_of_line

HOST = "kotsu.city.kobe.lg.jp"
ADDRESS = f"https://{HOST}/subway/timetable1"
NETWORK = GtfsNetwork(
    id="kobe-subway",
    name="Kobe Municipal Subway",
    area="Kobe, Hyogo",
    gtfs_url=f"https://{HOST}/subway/timetable/",
    realtime_urls=(),
)
CREDIT = (
    f"Timetables of the Kobe Municipal Subway read from {HOST} by this installation, for private use. Scheduled times "
    "only; not affiliated with the City of Kobe"
)

STATIONS = tuple(
    PageStation(code, name, en, kana, latitude, longitude)
    for page, code, name, en, kana, latitude, longitude in kobe_subway_data.STATIONS
)
PAGES = {code: page for page, code, *_ in kobe_subway_data.STATIONS}
# The name of a station as the destinations are written (without what is in brackets).
SHORT = {station.id: re.sub(r"（.*?）", "", station.name) for station in STATIONS}
LINES = tuple(
    PageLine(line, name, en, tuple(PageStop(code, PAGES[code], "1", "1") for code in codes.split()))
    for line, name, en, codes in kobe_subway_data.LINES
)
# The kinds of day of a page: the label of the table, and what it is in the timetable.
DAYS = {"平日": "0", "土日・祝日": "1"}
KINDS = {"0": "weekday", "1": "holiday"}
# Hours 0 to 3 are after midnight: they belong to the service day before.
FIRST_HOUR = 4

_TITLE = re.compile(r'<span class="current-list_item_title">\s*([A-Z]\d\d)[\s　]')
_TABS = re.compile(r'<li class="route-destination__btn[^"]*">\s*<button>(.*?)</button>\s*</li>', re.DOTALL)
_SUB = re.compile(r'<li\s+class="route-timetable__btn[^"]*">\s*(.*?)\s*</li>', re.DOTALL)
_TABLE = re.compile(r"<table[^>]*>(.*?)</table>", re.DOTALL)
_ROW = re.compile(r"<tr>\s*<td[^>]*>\s*(\d{1,2})\s*</td>\s*<td[^>]*>(.*?)</td>\s*</tr>", re.DOTALL)
_LEGEND = re.compile(r'<div class="box">(.*?)</div>', re.DOTALL)
_ENTRY = re.compile(r"(\S*?)：([^（）\s]+?)行(?:（For ([^）]*)）)?")
_DEPARTURE = re.compile(r"([^\d\s　]*)(\d{1,2})")


def _text(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


class KobeSubwayProvider(StationPagesProvider):
    """The Kobe subway: every station and line, each page read when a station or a journey needs it."""

    id = "kobe-subway"
    name = "Kobe Municipal Subway"
    area = "Japan"
    url = "https://kotsu.city.kobe.lg.jp/subway/"
    needs_network = True
    host = HOST
    networks = (NETWORK,)
    stations = STATIONS
    page_lines = LINES
    # Where a change is made on foot between two stations of the two lines: Sannomiya (S03) and Sannomiya-Hanadokeimae
    # (K01), a walk of 350 m; at Shin-Nagata (S09 and K10) the two have the same place.
    transfers: ClassVar[Mapping[str, str]] = {"K01": "S03", "K10": "S09"}
    credit = CREDIT
    route_type = ROUTE_METRO
    # From December 30 to January 3 the timetable of the Saturdays, Sundays and holidays runs, as the Transportation
    # Bureau announces it for 2026-27 (the image of https://kotsu.city.kobe.lg.jp/news/information/bus/
    # winter-holiday-timetable/, read on 2026-12-23): the 28th and 29th and January 4 are weekdays.
    extra_holidays = ((12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

    def page_url(self, page: Page) -> str:
        return f"{ADDRESS}/{page.code}/"

    # ── A page ─────────────────────────────────────────────────────────────────────────────────────────────────────
    def parse_page(self, text: str) -> tuple[str, list[list[Any]]] | None:
        """The departures: [way ("1" toward the end of the line, "2" toward the beginning), kind of day ("0" weekdays,
        "1" Saturdays, Sundays and holidays), minute of the service day, destination, its English name]. A page whose
        direction, day, mark or cell cannot be read is no page."""
        title = _TITLE.search(text)
        labels = [_text(label) for label in _TABS.findall(text)]
        blocks = text.split("route-destination__tabitem")[1:]
        if title is None or title[1] not in STOPS or not labels or len(blocks) != len(labels):
            return None
        rows: list[list[Any]] = []
        for label, block in zip(labels, blocks, strict=True):
            way = self._way(label, title[1])
            found = self._block(block)
            if way is None or found is None:
                return None
            rows += [[way, *row] for row in found]
        return ("", rows) if rows else None

    @staticmethod
    def _way(label: str, code: str) -> str | None:
        """Which way a tab goes, from the stations of the line its label names (the longest names first, so that
        Shin-Nagata is not Nagata) against the place of this station."""
        line, here = STOPS[code]
        names = sorted(((SHORT[c], i) for i, c in enumerate(line)), key=lambda item: -len(item[0]))
        rest, places = label.removesuffix("方面行"), []
        for name, place in names:
            if name in rest:
                places.append(place)
                rest = rest.replace(name, "\0" * len(name))
        if places and all(place < here for place in places):
            return "2"
        return "1" if places and all(place > here for place in places) else None

    @staticmethod
    def _block(html: str) -> list[list[Any]] | None:
        legend = {
            mark or "無印": (dest, english or "")
            for entry in _LEGEND.findall(html)
            for mark, dest, english in _ENTRY.findall(_text(entry))
        }
        days = [DAYS.get(_text(label)) for label in _SUB.findall(html)]
        tables = _TABLE.findall(html)
        if not legend or len(days) != len(tables) or None in days or len(set(days)) != len(days):
            return None
        found: list[list[Any]] = []
        for day, table in zip(days, tables, strict=True):
            for hour, cell in _ROW.findall(table):
                shown = _text(cell).replace("　", " ").split()
                for token in shown:
                    parsed = _DEPARTURE.fullmatch(token)
                    if (
                        parsed is None
                        or int(parsed[2]) > 59
                        or int(hour) > 27
                        or (parsed[1] and parsed[1] not in legend)
                    ):
                        return None
                    destination, english = legend[parsed[1] or "無印"]
                    minute = (int(hour) + 24 if int(hour) < FIRST_HOUR else int(hour)) * 60 + int(parsed[2])
                    found.append([day, minute, destination, english])
        return found

    # ── The trains ─────────────────────────────────────────────────────────────────────────────────────────────────
    def assemble(self, pages: Mapping[Page, PageData]) -> list[PageTrip]:
        english: dict[str, str] = {}
        for data in pages.values():
            for _, _, _, destination, name in data.rows:
                if name:
                    english.setdefault(destination, name)
        stations = {SHORT[station.id]: station.en for station in STATIONS if station.en}
        trips: list[PageTrip] = []
        for line in self.page_lines:
            if any(Page(stop.code, "1") in pages for stop in line.stops):
                trips += trips_of_line(
                    line,
                    SHORT,
                    partial(self._departures, pages),
                    KINDS,
                    lambda name: english.get(name, stations.get(name, name)),
                )
        return sorted(trips, key=lambda trip: (trip.service, trip.calls[0].departure, trip.id))

    def _departures(
        self, pages: Mapping[Page, PageData], key: str, place: int, stop: PageStop, kind: str
    ) -> list[Node] | None:
        """The departures at a stop of a way: `None` where the page was not read, none where it was and shows nothing
        that way (the end of a line)."""
        data = pages.get(Page(stop.code, "1"))
        rows = [] if data is None else [row for row in data.rows if (row[0], row[1]) == (key, kind)]
        return None if data is None else [Node(place, row[2], row[3]) for row in sorted(rows, key=lambda r: r[2:4])]


# Where each station is on its line: its code to (the codes of the line's stations, its place among them).
STOPS = {
    code: ([stop.station for stop in line.stops], place)
    for line in LINES
    for place, code in enumerate(stop.station for stop in line.stops)
}
