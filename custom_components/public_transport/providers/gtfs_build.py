"""The GTFS zip of timetables the companies do not publish as GTFS: what the providers that make their own zip share.

Seibu's pages (`station_pages.py`) and the open timetables of the subways of Fukuoka and Nagoya (`open_data.py`) end in
the same shape: stations, lines and trains (each with the calls it was seen at), written as a GTFS zip kept in the usual
place, so that the GTFS provider and the journey engine work on it without changes.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .gtfs import WEEKDAYS, GtfsNetwork
from .japan import japan_holidays

# The days of the timetable made: from a week before it was made to this many days after.
CALENDAR_DAYS = 400
TIMEZONE = "Asia/Tokyo"
# The kinds of day a timetable may have: Monday to Friday, Saturdays, Sundays (and national holidays), and Saturdays,
# Sundays and national holidays together. A national holiday is a Sunday: it runs the service of Sundays.
SERVICES = {"weekday": "WEEKDAY", "saturday": "SATURDAY", "sunday": "SUNDAY", "holiday": "HOLIDAY"}
ROUTE_TRAIN, ROUTE_METRO = 2, 1


@dataclass(frozen=True, slots=True)
class PageStation:
    id: str
    name: str
    en: str | None = None
    kana: str | None = None
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True, slots=True)
class PageStop:
    """A station on a line: its page code, and the direction digits of its pages toward the beginning (`up`) and
    toward the end (`down`) of the line's stops, empty where there is none (the end of the line)."""

    station: str
    code: str
    up: str
    down: str


@dataclass(frozen=True, slots=True)
class PageLine:
    id: str
    name: str
    en: str | None
    stops: tuple[PageStop, ...]


@dataclass(frozen=True, slots=True)
class Call:
    """A train at a station, in seconds after midnight of its service day (past 24 h after midnight)."""

    station: str
    arrival: int
    departure: int
    board: bool = True  # False: the call is only an estimated arrival, nobody boards there


@dataclass(slots=True)
class PageTrip:
    id: str
    line: str
    service: str  # a key of `SERVICES`
    headsign: str
    headsign_en: str
    number: str
    direction: int
    calls: list[Call] = field(default_factory=list)
    # The days it runs when they are written for this train (a train that does not run on every day of its kind of
    # day): then `service` only says which timetable it belongs to, and the train runs on these days only.
    dates: tuple[date, ...] = ()


def hms(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def csv_text(header: list[str], rows: Iterable[Iterable[Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def build_zip(
    network: GtfsNetwork,
    stations: Iterable[PageStation],
    lines: Iterable[PageLine],
    trips: Iterable[PageTrip],
    today: date,
    extra_holidays: Iterable[tuple[int, int]] = (),
    route_type: int = ROUTE_TRAIN,
) -> bytes:
    """The GTFS zip of the trains read from a company's timetables, with a "map" trip for each line and direction that
    has stops (calls with no time, on a day no service runs): they tell which lines serve a station. The days are the
    weekdays and the Saturdays, Sundays and national holidays (and the `extra_holidays` of the company), from a week
    before `today` for `CALENDAR_DAYS`. The services of Saturdays and of Sundays are written when a trip uses one: a
    national holiday on a Saturday runs the service of Sundays."""
    start, end = today - timedelta(days=7), today + timedelta(days=CALENDAR_DAYS)
    stations, lines, trips = list(stations), list(lines), list(trips)
    names = {s.id: s.name for s in stations}
    translations: list[list[str]] = []
    for station in stations:
        for language, text in (("en", station.en), ("ja-Hrkt", station.kana)):
            if text:
                translations.append(["stops", "stop_name", language, text, station.id, "", ""])
    translations.extend(["routes", "route_short_name", "en", line.en, line.id, "", ""] for line in lines if line.en)
    # The headsign of a map trip is the name of the station it ends at; the others are the company's own texts.
    headsigns = {s.name: s.en for s in stations if s.en} | {t.headsign: t.headsign_en for t in trips if t.headsign_en}
    translations.extend(["trips", "trip_headsign", "en", en, "", "", ja] for ja, en in sorted(headsigns.items()))

    trip_rows, time_rows = [], []
    for line in lines:
        for direction, step in ((0, 1), (1, -1)):
            stops = line.stops[::step]
            if len(stops) < 2:
                continue
            trip_id = f"map-{line.id}-{direction}"
            trip_rows.append([line.id, "MAP", trip_id, names.get(stops[-1].station, ""), "", direction])
            time_rows.extend([trip_id, "", "", stop.station, number, 0, 0] for number, stop in enumerate(stops, 1))
    seen: set[str] = set()
    dated: dict[tuple[date, ...], str] = {}
    for trip in trips:
        trip_id = trip.id
        while trip_id in seen:
            trip_id += "+"
        seen.add(trip_id)
        service = SERVICES[trip.service]
        if trip.dates:
            service = dated.setdefault(trip.dates, f"DATES{len(dated) + 1}")
        trip_rows.append([trip.line, service, trip_id, trip.headsign, trip.number, trip.direction])
        time_rows.extend(
            [trip_id, hms(call.arrival), hms(call.departure), call.station, number, 0 if call.board else 1, 0]
            for number, call in enumerate(trip.calls, 1)
        )

    extra, off = tuple(extra_holidays), set()
    for year in range(start.year, end.year + 1):
        days = japan_holidays(year) | {date(year, month, day) for month, day in extra}
        off |= {day for day in days if start <= day <= end}
    # A day off that falls on a weekday: the service of weekdays does not run, the one of weekends does.
    exceptions = [
        [SERVICES[service], day.strftime("%Y%m%d"), kind]
        for day in sorted(off)
        if day.weekday() < 5
        for service, kind in (("weekday", 2), ("holiday", 1))
    ]
    exceptions += [[service, day.strftime("%Y%m%d"), 1] for days, service in dated.items() for day in sorted(days)]
    used = {trip.service for trip in trips if not trip.dates}
    calendar = [
        [SERVICES["weekday"], 1, 1, 1, 1, 1, 0, 0],
        [SERVICES["holiday"], 0, 0, 0, 0, 0, 1, 1],
    ]
    if "saturday" in used:
        calendar.append([SERVICES["saturday"], 0, 0, 0, 0, 0, 1, 0])
        exceptions += [[SERVICES["saturday"], day.strftime("%Y%m%d"), 2] for day in sorted(off) if day.weekday() == 5]
    if "sunday" in used:
        calendar.append([SERVICES["sunday"], 0, 0, 0, 0, 0, 0, 1])
        exceptions += [[SERVICES["sunday"], day.strftime("%Y%m%d"), 1] for day in sorted(off) if day.weekday() < 6]
    span = [start.strftime("%Y%m%d"), end.strftime("%Y%m%d")]
    files = {
        "agency.txt": csv_text(
            ["agency_id", "agency_name", "agency_url", "agency_timezone"],
            [["A", network.name, "https://example.org", TIMEZONE]],
        ),
        "stops.txt": csv_text(
            ["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type", "parent_station"],
            [
                [
                    s.id,
                    s.name,
                    "" if s.latitude is None else s.latitude,
                    "" if s.longitude is None else s.longitude,
                    0,
                    "",
                ]
                for s in stations
            ],
        ),
        "routes.txt": csv_text(
            ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
            [[line.id, "A", line.name, "", route_type] for line in lines],
        ),
        "trips.txt": csv_text(
            ["route_id", "service_id", "trip_id", "trip_headsign", "trip_short_name", "direction_id"], trip_rows
        ),
        "stop_times.txt": csv_text(
            [
                "trip_id",
                "arrival_time",
                "departure_time",
                "stop_id",
                "stop_sequence",
                "pickup_type",
                "drop_off_type",
            ],
            time_rows,
        ),
        "calendar.txt": csv_text(
            ["service_id", *WEEKDAYS, "start_date", "end_date"], [[*row, *span] for row in calendar]
        ),
        "calendar_dates.txt": csv_text(["service_id", "date", "exception_type"], exceptions),
        "translations.txt": csv_text(
            ["table_name", "field_name", "language", "translation", "record_id", "record_sub_id", "field_value"],
            translations,
        ),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return out.getvalue()
