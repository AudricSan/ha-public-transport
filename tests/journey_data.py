"""Small GTFS networks for the journeys, written from a few lines: stops, trips and the time of each call."""

from __future__ import annotations

from pathlib import Path

from custom_components.public_transport.providers.gtfs import GtfsStatic

from .gtfs_data import _csv, _zip

ZONE = "Asia/Tokyo"
# Every service runs on the days of its weekdays string (Monday first), whatever the year, but for its exceptions.
SERVICES = {"DAILY": "1111111", "WEEKDAY": "1111100"}
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def call(text: str) -> tuple[str, str, str]:
    """(arrival, departure, extra) of a call written "08:10" (both), "08:10/08:12", "/08:12" (departure only),
    "08:10/" (arrival only) or "" (none: the train passes the stop); seconds may follow ("08:20:59"); "!p" at the end
    forbids boarding, "!d" alighting."""
    extra = ""
    for flag in ("!p", "!d"):
        if text.endswith(flag):
            text, extra = text.removesuffix(flag), extra + flag
    arrival, _, departure = text.partition("/")
    if "/" not in text:
        departure = arrival
    return arrival, departure, extra


def zip_bytes(
    stops: dict[str, tuple[str, float, float]],
    trips: dict[str, tuple[str, str, str, list[tuple[str, str]]]],
    *,
    exceptions: tuple[str, ...] = (),
    zone: str = ZONE,
    extra_services: dict[str, str] | None = None,
    numbers: dict[str, str] | None = None,
) -> bytes:
    """A network as a GTFS zip: `stops` are id -> (name, latitude, longitude); `trips` are trip id -> (line, service,
    headsign, [(stop id, call), ...]); `exceptions` are calendar_dates rows "service,YYYYMMDD,type"; `numbers` are
    trip id -> train number (trip_short_name)."""
    services = {**SERVICES, **(extra_services or {})}
    lines = sorted({line for line, *_ in trips.values()})
    times = []
    for trip_id, (_, _, _, calls) in trips.items():
        for sequence, (stop_id, text) in enumerate(calls, 1):
            arrival, departure, extra = call(text)
            seconds = [f"{t}:00" if t.count(":") == 1 else t for t in (arrival, departure)]
            flags = "1,1" if not (arrival or departure) else f"{int('!p' in extra)},{int('!d' in extra)}"
            times.append(f"{trip_id},{seconds[0]},{seconds[1]},{stop_id},{sequence},{flags}")
    files = {
        "agency.txt": _csv("agency_id,agency_name,agency_url,agency_timezone", f"A,Test,https://example.org,{zone}"),
        "stops.txt": _csv(
            "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station",
            *(f"{sid},{name},{lat},{lon},0," for sid, (name, lat, lon) in stops.items()),
        ),
        "routes.txt": _csv(
            "route_id,agency_id,route_short_name,route_long_name,route_type,route_color,route_text_color",
            *(f"{line},A,{line},,1,0067B0," for line in lines),
        ),
        "trips.txt": _csv(
            "route_id,service_id,trip_id,trip_headsign,direction_id,trip_short_name",
            *(
                f"{line},{service},{trip_id},{head},0,{(numbers or {}).get(trip_id, '')}"
                for trip_id, (line, service, head, _) in trips.items()
            ),
        ),
        "calendar.txt": _csv(
            "service_id," + ",".join(DAYS) + ",start_date,end_date",
            *(f"{name},{','.join(days)},20200101,20991231" for name, days in services.items()),
        ),
        "stop_times.txt": _csv(
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type", *times
        ),
    }
    if exceptions:
        files["calendar_dates.txt"] = _csv("service_id,date,exception_type", *exceptions)
    return _zip(files)


def write(path: Path, stops: dict[str, tuple[str, float, float]], trips: dict, **kwargs) -> GtfsStatic:
    """A network on disk (see `zip_bytes`), read."""
    zip_path = path.with_suffix(".zip")
    zip_path.write_bytes(zip_bytes(stops, trips, **kwargs))
    return GtfsStatic.load(zip_path)
