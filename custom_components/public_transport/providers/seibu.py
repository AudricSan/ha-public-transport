"""Seibu Railway (Tokyo, Saitama) from the timetable pages of its official website, seibu.ekitan.com.

Seibu publishes no open data: each installation reads, for its own private use, the pages of the stations it needs
(`providers/station_pages.py` does the reading, politely). A page lists the departures of one station in one direction,
for the weekdays and for the Saturdays, Sundays and national holidays together; each departure has an identifier
`<line and direction>-<middle>-<number>` whose middle changes along the way (when the train changes line or type) and
whose number stays. The pages give the departures only: the trains are joined across the pages by that identifier.

- A train is one number on one day type: the pieces of its identifier that follow each other (the same direction, a
  middle at most 2 away, the same destination, the next call within an hour of the last one) are one train. This was
  checked against the train pages of 180 trains: 1,790 of their 1,792 calls found, and none too many.
- The arrival at the end of a train's run (the destination, which shows no departure in that direction) is not on any
  page: it is estimated from the running time between the last station seen and the destination, from the departures
  of other trains between them (the shortest of those of the same type, else of any type; else, in the other direction,
  plus a minute, as the running time that way is not the same).
- A train that goes on to the Tokyo Metro leaves Seibu at Kotake-mukaihara, the end of the Seibu Yurakucho Line, whose
  page in that direction does not exist either: its arrival there is estimated the same way.
- A departure is also the arrival at a station that shows no other time: a call has one time, the departure's.
- The type of the train goes with its destination (the headsign: "急行 西武新宿"); the pages show no platform.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from html import unescape
from itertools import pairwise
from typing import Any, ClassVar

from . import seibu_data
from .gtfs import GtfsNetwork
from .gtfs_build import Call, PageLine, PageStation, PageStop, PageTrip
from .station_pages import Page, PageData, RunTimes, StationPagesProvider

HOST = "seibu.ekitan.com"
ADDRESS = f"https://{HOST}/norikae/timetable/station"
NETWORK = GtfsNetwork(
    id="seibu",
    name="Seibu Railway",
    area="Tokyo, Saitama",
    gtfs_url=f"{ADDRESS}/",
    realtime_urls=(),
)
CREDIT = (
    f"Timetables of Seibu Railway read from {HOST} by this installation, for private use. Scheduled times only; "
    "not affiliated with Seibu"
)

STATIONS = tuple(PageStation(*station) for station in seibu_data.STATIONS)
_NAMES = {station.name: station for station in STATIONS}


def _stop(text: str) -> PageStop:
    station, code, up, down = text.split(":")
    return PageStop(station, code, up.replace("-", ""), down.replace("-", ""))


LINES = tuple(
    PageLine(line, name, en, tuple(_stop(text) for text in stops)) for line, name, en, stops in seibu_data.LINES
)

# The English names of the types of train as the pages write them (full-width letters read as plain ones).
TYPES_EN = {
    "各駅停車": "Local",
    "準急": "Semi-Express",
    "急行": "Express",
    "快速": "Rapid",
    "快速急行": "Rapid Express",
    "通勤急行": "Commuter Express",
    "通勤準急": "Commuter Semi-Express",
    "特急小江戸": "Limited Express Koedo",
    "特急ちちぶ": "Limited Express Chichibu",
    "特急むさし": "Limited Express Musashi",
    "Fライナー": "F Liner",
    "拝島ライナー": "Haijima Liner",
    "S-TRAIN": "S-TRAIN",
}

_ITEM = re.compile(
    r"<li\s+@click=\"openOneTrainTimetable\(([^)]*)\)\"\s+class=\"ekltip[^\"]*\"\s*>(.*?)</li>", re.DOTALL
)
_REVISION = re.compile(r"class=\"ekrevisiondate\"[^>]*>\s*<span>\s*(\d{4})年(\d{1,2})月(\d{1,2})日改正")
_TRAIN = re.compile(r"\d+-\d+-\d+(?:_\d+)?")
_CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)")
# Where the trains of a line go on to another company: the line, and its station there. The S-TRAIN is left out, as it
# passes that station without taking passengers.
THROUGH = {"3": "2121"}
NOT_THROUGH = "S-TRAIN"
# A train seen at stations of two pages is the same when the next call follows within this many minutes.
JOIN_WINDOW = 60
# Hours after midnight are written 0 to 3: they belong to the service day before.
FIRST_HOUR = 4


def _span(block: str, name: str) -> str:
    found = re.search(rf"<span class=\"{name}[^\"]*\">([^<]*)</span>", block)
    return unescape(found[1]).strip() if found else ""


def _minute(clock: str) -> int:
    """Minutes after the service day's midnight of a time written "H:MM" (0:05 is 24:05)."""
    hours, minutes = (int(part) for part in clock.split(":"))
    return (hours + 24 if hours < FIRST_HOUR else hours) * 60 + minutes


def _main_type(kind: str) -> str:
    """The type of the train in Seibu's own territory ("準急:東京メトロ線内各停" is a semi-express that then runs
    local on the Tokyo Metro)."""
    return kind.split(":")[0]


def _plain(kind: str) -> str:
    """A type with its full-width letters as plain ones."""
    return unicodedata.normalize("NFKC", kind).replace("−", "-")


@dataclass(slots=True)
class _Call:
    minute: int
    rank: int  # the place along the line, in the direction of the page (breaks ties of the same minute)
    station: str
    kind: str
    destination: str


@dataclass(slots=True)
class _Piece:
    """The calls of one train identifier on one day type: what the pages of one line show of a train."""

    ident: str
    line: str
    step: int
    calls: list[_Call] = field(default_factory=list)

    def follows_in(self, chain: list[_Piece]) -> bool:
        """Whether this piece continues the train made of `chain` (see the module's text)."""
        last, first = chain[-1].calls[-1], self.calls[0]
        before, after = chain[-1].ident.split("-"), self.ident.split("-")
        if before[0][-2:] != after[0][-2:] or last.destination != first.destination:
            return False
        if abs(int(before[1]) - int(after[1])) > 2 or not 0 <= first.minute - last.minute <= JOIN_WINDOW:
            return False
        # A train that stops at the same station twice is two trains (but at the junction, where both pages show it).
        seen = {call.station for piece in chain for call in piece.calls}
        return all(call.station not in seen or (call is first and call.station == last.station) for call in self.calls)


class SeibuProvider(StationPagesProvider):
    """Seibu Railway: every station and line, each page read when a station or a journey needs it."""

    id = "seibu"
    name = "Seibu Railway"
    area = "Japan"
    url = "https://www.seiburailway.jp"
    needs_network = True
    host = HOST
    networks: ClassVar[tuple[GtfsNetwork, ...]] = (NETWORK,)
    stations: ClassVar[tuple[PageStation, ...]] = STATIONS
    page_lines: ClassVar[tuple[PageLine, ...]] = LINES
    # From December 30 to January 3, as Seibu announces it (https://www.seiburailway.jp/file.jsp?id=29017 for 2026-27).
    credit = CREDIT
    extra_holidays: ClassVar[tuple[tuple[int, int], ...]] = ((12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

    def page_url(self, page: Page) -> str:
        return f"{ADDRESS}/{page.code}/d{page.direction}?dw=0"

    # ── A page ─────────────────────────────────────────────────────────────────────────────────────────────────────
    def parse_page(self, text: str) -> tuple[str, list[list[Any]]] | None:
        """The revision date and the departures: [identifier, day type ("0" weekdays, "1" Saturdays, Sundays and
        holidays), "H:MM", type of train, destination]. A page with an item that cannot be read is no page."""
        items = _ITEM.findall(text)
        if not items or len(items) != text.count('class="ekltip'):
            return None
        rows: list[list[Any]] = []
        for arguments, block in items:
            args = [arg.strip().strip("'") for arg in arguments.split(",")]
            clock, kind, destination = _span(block, "ekldeptime"), _span(block, "ekltraintype"), _span(block, "ekldest")
            if (
                len(args) != 5
                or not _TRAIN.fullmatch(args[0])
                or args[-1] not in ("0", "1")
                or not _CLOCK.fullmatch(clock)
                or int(clock.split(":")[0]) > 23
                or not kind
                or not destination
            ):
                return None
            rows.append([args[0], args[-1], clock, kind, destination])
        found = _REVISION.search(text)
        revision = date(int(found[1]), int(found[2]), int(found[3])).isoformat() if found else ""
        return revision, rows

    # ── The trains ─────────────────────────────────────────────────────────────────────────────────────────────────
    def assemble(self, pages: Mapping[Page, PageData]) -> list[PageTrip]:
        pieces: dict[tuple[str, str], _Piece] = {}
        for page, data in sorted(pages.items()):
            where = self.line_map.info.get(page)
            if where is None:
                continue
            for ident, day, clock, kind, destination in data.rows:
                piece = pieces.setdefault((ident, day), _Piece(ident, where.line, where.step))
                piece.calls.append(_Call(_minute(clock), where.position * where.step, where.station, kind, destination))
        by_number: dict[tuple[str, str], list[_Piece]] = defaultdict(list)
        for (ident, day), piece in pieces.items():
            piece.calls.sort(key=lambda call: (call.minute, call.rank))
            by_number[ident.rsplit("-", 1)[1].split("_")[0], day].append(piece)
        trains: list[tuple[str, str, list[_Piece]]] = []
        for (number, day), group in by_number.items():
            chains: list[list[_Piece]] = []
            for piece in sorted(group, key=lambda p: (p.calls[0].minute, p.ident)):
                chain = next((c for c in chains if _joins(c, piece)), None)
                if chain is None:
                    chains.append([piece])
                else:
                    chain.append(piece)
            trains.extend((number, day, chain) for chain in chains)
        calls = [(number, day, chain, _calls(chain)) for number, day, chain in trains]
        runs = _Runs()
        for _, _, _, items in calls:
            runs.learn(items)
        trips = [self._trip(number, day, chain, items, runs) for number, day, chain, items in calls]
        return sorted(trips, key=lambda trip: (trip.service, trip.calls[0].departure, trip.id))

    def _trip(self, number: str, day: str, chain: list[_Piece], items: list[_Call], runs: _Runs) -> PageTrip:
        first, last = items[0], items[-1]
        destination = last.destination
        trip = PageTrip(
            id=f"{number}-{day}-{first.minute}-{first.station}",
            line=chain[0].line,
            service="weekday" if day == "0" else "holiday",
            headsign=f"{_main_type(first.kind)} {destination}",
            headsign_en=self._headsign_en(first.kind, destination),
            number=number,
            direction=0 if chain[0].step > 0 else 1,
            calls=[Call(call.station, call.minute * 60, call.minute * 60) for call in items],
        )
        arrival = self._arrival_at_end(chain, items, runs)
        if arrival is not None:
            station, minute = arrival
            trip.calls.append(Call(station, minute * 60, minute * 60, board=False))
        return trip

    @staticmethod
    def _headsign_en(kind: str, destination: str) -> str:
        main = _plain(_main_type(kind))
        station = _NAMES.get(destination)
        return f"{TYPES_EN.get(main, _main_type(kind))} {station.en if station and station.en else destination}"

    @staticmethod
    def _arrival_at_end(chain: list[_Piece], items: list[_Call], runs: _Runs) -> tuple[str, int] | None:
        """The destination (else, for a train that goes on to another company, the station where it leaves Seibu) and
        the minute a train that shows no call there arrives (estimated; None if it cannot be)."""
        last = items[-1]
        station = _NAMES.get(last.destination)
        end = station.id if station else None
        if station is None and chain[-1].step < 0 and _plain(_main_type(last.kind)) != NOT_THROUGH:
            end = THROUGH.get(chain[-1].line)
        if end is None or any(call.station == end for call in items):
            return None
        run = runs.between(last.station, end, last.kind)
        return None if run is None else (end, last.minute + run)


def _joins(chain: list[_Piece], piece: _Piece) -> bool:
    try:
        return piece.follows_in(chain)
    except (IndexError, ValueError):
        return False


def _calls(chain: list[_Piece]) -> list[_Call]:
    """The calls of a train, in time order, with one call where two pieces both show the junction station."""
    items: list[_Call] = []
    for piece in chain:
        for call in piece.calls:
            if not items or items[-1].station != call.station:
                items.append(call)
    return items


class _Runs(RunTimes):
    """What the pages say of the time it takes to run from a station to the next one the train calls at."""

    def learn(self, calls: list[_Call]) -> None:
        """The shortest gap between the departures from a station and from the next one, by type of train and any."""
        for before, after in pairwise(calls):
            self.add(before.station, after.station, before.kind, after.minute - before.minute)

    def between(self, start: str, end: str, kind: str) -> int | None:
        """The minutes to run from `start` to `end` for a train of this type: what trains that ran it say (the same
        type first), else what those running the other way say, plus one minute."""
        for first, second, extra in ((start, end, 0), (end, start, 1)):
            run = self.get(first, second, kind)
            if run is not None:
                return run + extra
        return None
