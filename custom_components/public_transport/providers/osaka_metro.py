"""Osaka Metro (大阪メトロ) from the timetable pages of its official website, kensaku.osakametro.co.jp.

Osaka Metro publishes no open data: each installation reads, for its own private use, the pages of the stations it
needs (`providers/station_pages.py` does the reading, politely). A page lists the departures of one station on one
line in one direction, for the weekdays (`id="weekday"`) and for the Saturdays, Sundays and national holidays
(`id="holiday"`, 土・日・休日): a row for each hour, a cell for each departure with the mark of its destination above
its minute. The legend under the table (`class="hanrei"`) says what each mark is (`新…新大阪行`) and what no mark is
(`無印…`): it is read on every page, nothing is assumed. The pages show no train number: the trains are made of the
departures at the stations of a line by `train_join.py`, which joins them where it is sure (see its text).

- A journey reads the pages of the stations along the way from the departure to the arrival, in the direction of the
  way (the joining needs the stations between), changes included; the other stations are not read.
- The Midosuji line is the site's line 1019, "御堂筋・北大阪急行線": its first five stations belong to the Kita-Osaka
  Kyuko Railway (北大阪急行電鉄), another company, whose trains the Midosuji line runs through (see
  `osaka_metro_data.py`).
- The arrival of a train at the last station of its run, which shows no departure, is estimated from the running time of
  the trains that go on, else of the other direction, plus a minute; it needs the pages of the other direction for the
  last stations. A line joined below `MIN_SHARE` is left as departures alone.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from functools import partial
from html import unescape
from typing import Any

from . import osaka_metro_data
from .gtfs import GtfsNetwork
from .gtfs_build import ROUTE_METRO, PageLine, PageStation, PageStop, PageTrip
from .station_pages import Page, PageData, StationPagesProvider
from .train_join import Node, trips_of_line

HOST = "kensaku.osakametro.co.jp"
ADDRESS = f"https://{HOST}/timetable/ja/sp/subway/dia"
NETWORK = GtfsNetwork(id="osaka-metro", name="Osaka Metro", area="Osaka", gtfs_url=f"{ADDRESS}/", realtime_urls=())
CREDIT = (
    f"Timetables of Osaka Metro read from {HOST} by this installation, for private use. Scheduled times only; "
    "not affiliated with Osaka Metro"
)

STATIONS = tuple(PageStation(*station) for station in osaka_metro_data.STATIONS)
NAMES = {station.id: station.name for station in STATIONS}
_ENGLISH = {station.name: station.en for station in STATIONS if station.en}


def _stop(text: str, number: str) -> PageStop:
    station, _, up, down = text.split(":")
    return PageStop(station, f"{station}-{number}", up.replace("-", ""), down.replace("-", ""))


LINES = tuple(
    PageLine(line, name, en, tuple(_stop(text, number) for text in stops))
    for line, name, en, number, stops in osaka_metro_data.LINES
)

# The days of a page, as the website's sections are named, and the kinds of day of the timetable they make.
SECTIONS = {"weekday": "0", "holiday": "1"}
DAYS = {"0": "weekday", "1": "holiday"}
# Hours 0 to 3 are after midnight: they belong to the service day before.
FIRST_HOUR = 4

_REVISION = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日現在")
_LEGEND = re.compile(r'<div class="hanrei">\s*(.*?)\s*(?:…+|\.{3,})\s*(.*?)行?\s*</div>', re.DOTALL)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_HOUR = re.compile(r'<td rowspan="\d+" class="time">\s*(\d{1,2})\s*</td>')
_CELL = re.compile(r"<td>(.*?)</td>", re.DOTALL)
_DEPARTURE = re.compile(r"\s*([^<]*?)\s*<br\s*/?>\s*(\d{1,2})\s*")


def _english(name: str) -> str:
    return _ENGLISH.get(name, name)


class OsakaMetroProvider(StationPagesProvider):
    """Osaka Metro: every station and line, each page read when a station or a journey needs it."""

    id = "osaka-metro"
    name = "Osaka Metro"
    area = "Japan"
    url = "https://subway.osakametro.co.jp/"
    needs_network = True
    host = HOST
    networks = (NETWORK,)
    stations = STATIONS
    page_lines = LINES
    credit = CREDIT
    route_type = ROUTE_METRO
    # From December 30 to January 3 the timetable of the Saturdays, Sundays and holidays runs, as Osaka Metro announces
    # it for 2026-27 (https://subway.osakametro.co.jp/guide/relief_service/2026_2027_nenmatsunenshi_dia.php, read on
    # 2026-12-23): the 28th and 29th and January 4 are weekdays.
    extra_holidays = ((12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

    def page_url(self, page: Page) -> str:
        station, _, line = page.code.partition("-")
        return f"{ADDRESS}/station/{station}/{line}/{page.direction}"

    # ── A page ─────────────────────────────────────────────────────────────────────────────────────────────────────
    def parse_page(self, text: str) -> tuple[str, list[list[Any]]] | None:
        """The revision date and the departures: [kind of day ("0" weekdays, "1" Saturdays, Sundays and holidays),
        minute of the service day, destination]. A page with a mark the legend does not explain, or a cell that
        cannot be read, is no page."""
        legend = {unescape(mark).strip(): unescape(dest).strip() for mark, dest in _LEGEND.findall(text)}
        starts = {name: text.find(f'id="{name}"') for name in SECTIONS}
        if not legend or min(starts.values()) < 0 or starts["weekday"] > starts["holiday"]:
            return None
        ends = {"weekday": starts["holiday"], "holiday": text.find('id="hanrei"', starts["holiday"])}
        rows: list[list[Any]] = []
        for name, kind in SECTIONS.items():
            found = self._section(text[starts[name] : ends[name] if ends[name] > 0 else len(text)], legend)
            if found is None:
                return None
            rows += [[kind, minute, destination] for minute, destination in found]
        revision = _REVISION.search(text)
        stamp = date(int(revision[1]), int(revision[2]), int(revision[3])).isoformat() if revision else ""
        return (stamp, rows) if rows else None

    @staticmethod
    def _section(html: str, legend: Mapping[str, str]) -> list[tuple[int, str]] | None:
        found: list[tuple[int, str]] = []
        hour: int | None = None
        for row in _ROW.findall(html):
            if "<th" in row:
                continue
            clock = _HOUR.search(row)
            if clock:
                hour = int(clock[1])
            for cell in _CELL.findall(_HOUR.sub("", row)):
                if not cell.strip():
                    continue
                parsed = _DEPARTURE.fullmatch(cell)
                if parsed is None or hour is None or int(parsed[2]) > 59 or hour > 27:
                    return None
                mark = unescape(parsed[1]).strip()
                destination = legend.get(mark or "無印")
                if destination is None:
                    return None
                found.append(((hour + 24 if hour < FIRST_HOUR else hour) * 60 + int(parsed[2]), destination))
        return found

    # ── The trains ─────────────────────────────────────────────────────────────────────────────────────────────────
    def assemble(self, pages: Mapping[Page, PageData]) -> list[PageTrip]:
        trips: list[PageTrip] = []
        for line in self.page_lines:
            if any(Page(stop.code, digit) in pages for stop in line.stops for digit in (stop.up, stop.down)):
                trips += trips_of_line(line, NAMES, partial(self._departures, pages), DAYS, _english)
        return sorted(trips, key=lambda trip: (trip.service, trip.calls[0].departure, trip.id))

    @staticmethod
    def _departures(
        pages: Mapping[Page, PageData], key: str, place: int, stop: PageStop, kind: str
    ) -> list[Node] | None:
        """The departures at a stop of a way: none where the station has no page that way, `None` where it was not
        read."""
        digit = stop.down if key == "1" else stop.up
        if not digit:
            return []
        data = pages.get(Page(stop.code, digit))
        if data is None:
            return None
        return [
            Node(place, minute, dest) for minute, dest in sorted((m, d) for when, m, d in data.rows if when == kind)
        ]
