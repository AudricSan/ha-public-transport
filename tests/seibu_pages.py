"""Pages of the Seibu timetable website written for the tests: the structure of the real ones, with invented trains."""

from __future__ import annotations

from dataclasses import dataclass, field

from custom_components.public_transport.providers import seibu
from custom_components.public_transport.providers.station_pages import Page

from . import gtfs_data as data

ZONE = "Asia/Tokyo"
REVISION = "2025年3月15日改正"
BY_NAME = {station.name: station for station in seibu.STATIONS}
# Both kinds of day, so that a test does not depend on the day it runs.
BOTH = ("0", "1")


def stop_of(line: str, name: str) -> tuple[int, seibu.PageStop]:
    """The place of a station among the stops of a line, and the stop."""
    stops = next(candidate for candidate in seibu.LINES if candidate.id == line).stops
    return next((i, stop) for i, stop in enumerate(stops) if stop.station == BY_NAME[name].id)


def page_of(line: str, name: str, way: str) -> Page:
    """The page of a station of a line toward the end ("down") or the beginning ("up") of its stops."""
    stop = stop_of(line, name)[1]
    return Page(stop.code, stop.down if way == "down" else stop.up)


def clock(minutes: float) -> str:
    """The time `minutes` from now in Tokyo, as the pages write it (hours 0 to 3 are after midnight)."""
    hms = data.gtfs_time(minutes, ZONE)
    hours, minute = int(hms[:2]) % 24, hms[3:5]
    return f"{hours}:{minute}"


@dataclass(frozen=True)
class Piece:
    """What one page of each station of a line shows of a train: one identifier, from station to station."""

    line: str
    way: str
    ident: str
    calls: tuple[tuple[str, str], ...]  # (station name, time "H:MM")
    destination: str
    kind: str = "各駅停車"
    days: tuple[str, ...] = BOTH


@dataclass
class Site:
    """The pages that were written, by page."""

    rows: dict[Page, list[list[str]]] = field(default_factory=dict)

    def add(self, *pieces: Piece) -> Site:
        for piece in pieces:
            for name, time in piece.calls:
                for day in piece.days:
                    self.rows.setdefault(page_of(piece.line, name, piece.way), []).append(
                        [piece.ident, day, time, piece.kind, piece.destination]
                    )
        return self

    def html(self, page: Page, revision: str = REVISION) -> str:
        return html(self.rows[page], revision)


def html(rows: list[list[str]], revision: str = REVISION) -> str:
    """A page: the revision date, and an item for each departure as the website writes them."""
    items = "\n".join(
        f"""<li @click="openOneTrainTimetable('{ident}','1234','20260101','800','{day}' )" class="ekltip bg-odd">
  <span class="ekldeptime">{time}</span>
  <span class="ekltraintype text-syasyu1404">{kind}</span>
  <span class="ekldest">{destination}</span>
  <span class="eklfirst_train"></span>
</li>"""
        for ident, day, time, kind, destination in rows
    )
    return f"""<html><head><title>test</title></head><body>
<div class="ekrevisiondate"><span>{revision}</span></div>
<ul>{items}</ul></body></html>"""


def pages_written(site: Site | None) -> dict[Page, str]:
    return {page: site.html(page) for page in (site.rows if site else {})}


def url_of(page: Page) -> str:
    return seibu.SeibuProvider.__new__(seibu.SeibuProvider).page_url(page)


def mock_site(aioclient_mock, site: Site | None = None, overrides: dict[Page, dict] | None = None) -> None:
    """Every page of the network answers, with the trains of `site` (a page with none shows one invented train), so
    that a page read by mistake does not fail the test by itself: the requests are what tests look at. `overrides`
    are other answers (a status, a text) of some pages."""
    for page, answer in (overrides or {}).items():
        aioclient_mock.get(url_of(page), **answer)
    pages = pages_written(site)
    for line in seibu.LINES:
        for stop in line.stops:
            for digit in (stop.up, stop.down):
                page = Page(stop.code, digit)
                if digit and page not in pages:
                    pages[page] = html(
                        [[f"9990110-{stop.code.replace('-', '')}-9999", "0", "5:00", "各駅停車", "所沢"]]
                    )
    for page, text in pages.items():
        aioclient_mock.get(url_of(page), text=text)


def trains(minutes: float = 0, number: str = "9001", offset: int = 0) -> tuple[Piece, ...]:
    """Two invented trains on the Ikebukuro line, toward the end: from Shakujii-koen to Tokorozawa, at `minutes`
    from now and 30 minutes later; identifiers `9990110-<offset + 1000>-<number>`."""
    return tuple(
        Piece(
            "1",
            "down",
            f"9990110-{1000 + offset + shift}-{int(number) + shift}",
            (
                ("石神井公園", clock(minutes + shift)),
                ("大泉学園", clock(minutes + shift + 3)),
                ("保谷", clock(minutes + shift + 6)),
                ("ひばりケ丘", clock(minutes + shift + 9)),
                ("東久留米", clock(minutes + shift + 12)),
                ("清瀬", clock(minutes + shift + 15)),
                ("秋津", clock(minutes + shift + 18)),
                ("所沢", clock(minutes + shift + 21)),
            ),
            "飯能",
        )
        for shift in (0, 30)
    )
