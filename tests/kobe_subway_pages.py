"""Pages of the Kobe subway timetable website written for the tests: the real structure, with invented trains."""

from __future__ import annotations

from dataclasses import dataclass, field

from custom_components.public_transport.providers import kobe_subway
from custom_components.public_transport.providers.station_pages import Page

from . import gtfs_data as data

ZONE = "Asia/Tokyo"
# By the name the destinations use: where two stations have it (Shin-Nagata), the one of the Seishin-Yamate line.
BY_NAME = {kobe_subway.SHORT[station.id]: station for station in reversed(kobe_subway.STATIONS)}
BOTH = ("weekday", "holiday")
MARKS = ("●", "▼", "■", "◆")
# The English names of the destinations as the legends write them.
ENGLISH = {
    "西神中央": "Seishin-chuo",
    "谷上": "Tanigami",
    "名谷": "Myodani",
    "新神戸": "Shin-Kobe",
    "新長田": "Shin-Nagata",
}


def url_of(page: Page) -> str:
    return kobe_subway.KobeSubwayProvider.__new__(kobe_subway.KobeSubwayProvider).page_url(page)


def line_of(code: str):
    return next(line for line in kobe_subway.LINES if any(stop.station == code for stop in line.stops))


def page_of(name: str) -> Page:
    """The page of a station (it holds both directions)."""
    return Page(kobe_subway.PAGES[BY_NAME[name].id], "1")


def clock(minutes: float) -> int:
    """The minute of the service day `minutes` from now in Tokyo (hours 0 to 3 are 24 to 27)."""
    hms = data.gtfs_time(minutes, ZONE)
    return (int(hms[:2]) % 24 + (24 if int(hms[:2]) % 24 < 4 else 0)) * 60 + int(hms[3:5])


def _table(departures: list[tuple[int, str]], marks: dict[str, str]) -> str:
    by_hour: dict[int, list[str]] = {}
    for minute, destination in sorted(departures):
        by_hour.setdefault(minute // 60 % 24, []).append(f"{marks[destination]}{minute % 60}")
    rows = "".join(
        f'<tr>\n<td width="39">{hour}</td>\n<td width="559">{"　".join(cells)}</td>\n</tr>\n'
        for hour, cells in by_hour.items()
    )
    return f'<div class="route-timetable__col"><table width="598">\n<tbody>\n{rows}</tbody>\n</table>\n</div>'


def tab(label: str, rows: dict[str, list[tuple[int, str]]], plain: str) -> tuple[str, str]:
    """A tab: its label, and its body: the two tables, and the legend of the direction."""
    marks = {plain: ""}
    for departures in rows.values():
        for _, destination in departures:
            marks.setdefault(destination, MARKS[len(marks) - 1])
    legend = "".join(
        f"{mark or '無印'}：{destination}行（For {ENGLISH.get(destination, destination)}）"
        for destination, mark in sorted(marks.items(), key=lambda item: item[1] != "")
    )
    body = (
        '<div class="route-destination__tabitem js-tab-item"><p class="route-timetable__pdf">PDF</p>'
        '<div class="route-timetable"><ul class="route-timetable__tab js-sub-tab">\n'
        '<li\n class="route-timetable__btn route-timetable__btn--green is-active">\n平日\n</li>\n'
        '<li class="route-timetable__btn route-timetable__btn--red">土日・祝日\n</li>\n</ul>'
        '<div class="route-destination__tab__content js-sub-tab-content">'
        f'<div class="route-destination__tab__item js-sub-tab-item is-active">{_table(rows["weekday"], marks)}</div>'
        f'<div class="route-destination__tab__item js-sub-tab-item">{_table(rows["holiday"], marks)}</div></div>'
        f'<div class="box">{legend}</div></div></div>'
    )
    return label, body


def html(code: str, name: str, tabs: list[tuple[str, str]]) -> str:
    """A page: the title with the code of the station, a tab for each direction."""
    buttons = "".join(f'<li class="route-destination__btn "><button>{label}</button></li>' for label, _ in tabs)
    return (
        f'<html><body><div class="main-body"><h1><span class="current-list_item_title">{code}　{name}駅</span></h1>'
        f'<div class="route-destination"><ul class="route-destination__tab js-tab">{buttons}</ul>'
        f'<div class="js-tab-content">{"".join(body for _, body in tabs)}</div></div></div></body></html>'
    )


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
    """The pages that were written, by page: for each, its departures by way and kind of day."""

    rows: dict[Page, dict[str, dict[str, list[tuple[int, str]]]]] = field(default_factory=dict)
    plain: dict[tuple[Page, str], str] = field(default_factory=dict)

    def add(self, *runs: Run) -> Site:
        for run in runs:
            for name, minute in run.calls:
                page = page_of(name)
                ways = self.rows.setdefault(page, {})
                for day in run.days:
                    ways.setdefault(run.way, {"weekday": [], "holiday": []})[day].append((minute, run.destination))
                self.plain.setdefault((page, run.way), run.destination)
        return self

    def html(self, page: Page) -> str:
        code = next(c for c, slug in kobe_subway.PAGES.items() if slug == page.code)
        line = line_of(code)
        codes = [stop.station for stop in line.stops]
        names = [kobe_subway.SHORT[c] for c in codes]
        here = codes.index(code)
        tabs = []
        for way in ("2", "1"):
            if way in self.rows[page]:
                ahead = names[:here][::-1] if way == "2" else names[here + 1 :]
                label = "・".join([ahead[0], ahead[-1]] if len(ahead) > 1 else ahead) + "方面行"
                tabs.append(tab(label, self.rows[page][way], self.plain[page, way]))
        station = next(s for s in kobe_subway.STATIONS if s.id == code)
        return html(code, station.name, tabs)


def pages_written(site: Site | None) -> dict[Page, str]:
    return {page: site.html(page) for page in (site.rows if site else {})}


def mock_site(aioclient_mock, site: Site | None = None, overrides: dict[Page, dict] | None = None) -> None:
    """Every page of the network answers (a page with no train shows one invented train), so that a page read by mistake
    does not fail the test by itself: the requests are what tests look at. `overrides` are other answers."""
    for page, answer in (overrides or {}).items():
        aioclient_mock.get(url_of(page), **answer)
    pages = pages_written(site)
    for station in kobe_subway.STATIONS:
        page = Page(kobe_subway.PAGES[station.id], "1")
        if page not in pages:
            codes = [stop.station for stop in line_of(station.id).stops]
            toward = kobe_subway.SHORT[codes[-1] if station.id != codes[-1] else codes[0]]
            only = tab(f"{toward}方面行", {"weekday": [(8 * 60, toward)], "holiday": []}, toward)
            pages[page] = html(station.id, station.name, [only])
    for page, text in pages.items():
        if page not in (overrides or {}):
            aioclient_mock.get(url_of(page), text=text)
