"""A minimal GTFS-realtime reader: the protobuf wire format decoded by hand, for the fields the integration uses.

GTFS-RT feeds are protocol buffers (https://gtfs.org/realtime/reference/). Decoding the few messages needed here
takes less code than a generated module and keeps the integration free of a protobuf dependency (whose versions
Home Assistant pins for its own integrations). Unknown fields are skipped, as protobuf readers do. A feed sent in
the JSON form of the same messages (SNCB) is read too.

Field numbers used (gtfs-realtime.proto):
- FeedMessage: 1 header, 2 entity
- FeedHeader: 3 timestamp
- FeedEntity: 1 id, 2 is_deleted, 3 trip_update, 5 alert
- TripUpdate: 1 trip, 2 stop_time_update, 5 delay
- TripDescriptor: 1 trip_id, 2 start_time, 3 start_date, 4 schedule_relationship, 5 route_id, 6 direction_id
- StopTimeUpdate: 1 stop_sequence, 2 arrival, 3 departure, 4 stop_id, 5 schedule_relationship
- StopTimeEvent: 1 delay, 2 time
- Alert: 1 active_period, 5 informed_entity, 7 effect, 8 url, 10 header_text, 11 description_text, 14 severity_level
- TimeRange: 1 start, 2 end; EntitySelector: 2 route_id, 4 trip, 5 stop_id
- TranslatedString: 1 translation; Translation: 1 text, 2 language
"""

from __future__ import annotations

import json
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

# Trip schedule relationships
TRIP_CANCELED = 3
# Stop time schedule relationships
STOP_SKIPPED = 1
STOP_NO_DATA = 2
# Alert severity levels (UNKNOWN 1, INFO 2, WARNING 3, SEVERE 4) and effects (NO_SERVICE 1, SIGNIFICANT_DELAYS 3)
SEVERITY_LEVELS = {2: 1, 3: 2, 4: 3}
GRAVE_EFFECTS = {1: 3, 2: 2, 3: 2, 4: 2}


class DecodeError(ValueError):
    """The bytes are not a valid protocol buffer."""


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(data):
            raise DecodeError("Truncated varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise DecodeError("Varint too long")


def fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """(field number, value) of a message: an int for varints and fixed numbers, bytes for length-delimited ones."""
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire == 1:
            value, pos = int.from_bytes(data[pos : pos + 8], "little"), pos + 8
        elif wire == 2:
            length, pos = _varint(data, pos)
            if pos + length > len(data):
                raise DecodeError("Truncated field")
            value, pos = data[pos : pos + length], pos + length
        elif wire == 5:
            value, pos = int.from_bytes(data[pos : pos + 4], "little"), pos + 4
        else:
            raise DecodeError(f"Unsupported wire type {wire}")
        if pos > len(data):
            raise DecodeError("Truncated field")
        yield number, value


def _signed(value: int) -> int:
    """int32/int64 varints: negative numbers are their 64-bit two's complement."""
    return value - (1 << 64) if value >= 1 << 63 else value


def _text(value: int | bytes) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


def _translated(data: bytes, languages: tuple[str, ...]) -> str:
    """The translation in the first preferred language, else the one without a language, else the first one."""
    found: list[tuple[str, str]] = []
    for number, value in fields(data):
        if number == 1 and isinstance(value, bytes):
            text = lang = ""
            for sub, item in fields(value):
                if sub == 1:
                    text = _text(item)
                elif sub == 2:
                    lang = _text(item).lower()
            found.append((lang, text))
    for wanted in languages:
        for lang, text in found:
            if lang.split("-")[0] == wanted:
                return text
    return next((text for lang, text in found if not lang), found[0][1] if found else "")


@dataclass(slots=True)
class StopTimeUpdate:
    stop_sequence: int | None = None
    stop_id: str | None = None
    arrival_time: int | None = None
    arrival_delay: int | None = None
    departure_time: int | None = None
    departure_delay: int | None = None
    relationship: int = 0


@dataclass(slots=True)
class TripUpdate:
    trip_id: str | None = None
    route_id: str | None = None
    direction_id: int | None = None
    start_date: str | None = None
    relationship: int = 0
    delay: int | None = None
    stop_time_updates: list[StopTimeUpdate] = field(default_factory=list)


@dataclass(slots=True)
class RtAlert:
    id: str
    header: str = ""
    description: str = ""
    url: str | None = None
    level: int = 1
    periods: list[tuple[int | None, int | None]] = field(default_factory=list)
    route_ids: list[str] = field(default_factory=list)
    stop_ids: list[str] = field(default_factory=list)


def _event(data: bytes) -> tuple[int | None, int | None]:
    """(time, delay) of a StopTimeEvent."""
    time = delay = None
    for number, value in fields(data):
        if number == 1 and isinstance(value, int):
            delay = _signed(value)
        elif number == 2 and isinstance(value, int):
            time = _signed(value)
    return time, delay


def _stop_time_update(data: bytes) -> StopTimeUpdate:
    update = StopTimeUpdate()
    for number, value in fields(data):
        if number == 1 and isinstance(value, int):
            update.stop_sequence = value
        elif number == 2 and isinstance(value, bytes):
            update.arrival_time, update.arrival_delay = _event(value)
        elif number == 3 and isinstance(value, bytes):
            update.departure_time, update.departure_delay = _event(value)
        elif number == 4:
            update.stop_id = _text(value)
        elif number == 5 and isinstance(value, int):
            update.relationship = value
    return update


def _trip_update(data: bytes) -> TripUpdate:
    trip = TripUpdate()
    for number, value in fields(data):
        if number == 1 and isinstance(value, bytes):
            for sub, item in fields(value):
                if sub == 1:
                    trip.trip_id = _text(item)
                elif sub == 3:
                    trip.start_date = _text(item)
                elif sub == 4 and isinstance(item, int):
                    trip.relationship = item
                elif sub == 5:
                    trip.route_id = _text(item)
                elif sub == 6 and isinstance(item, int):
                    trip.direction_id = item
        elif number == 2 and isinstance(value, bytes):
            trip.stop_time_updates.append(_stop_time_update(value))
        elif number == 5 and isinstance(value, int):
            trip.delay = _signed(value)
    return trip


def _alert(entity_id: str, data: bytes, languages: tuple[str, ...]) -> RtAlert:
    alert = RtAlert(id=entity_id)
    severity = effect = None
    for number, value in fields(data):
        if number == 1 and isinstance(value, bytes):
            start = end = None
            for sub, item in fields(value):
                if sub == 1 and isinstance(item, int):
                    start = item
                elif sub == 2 and isinstance(item, int):
                    end = item
            alert.periods.append((start, end))
        elif number == 5 and isinstance(value, bytes):
            for sub, item in fields(value):
                if sub == 2:
                    alert.route_ids.append(_text(item))
                elif sub == 5:
                    alert.stop_ids.append(_text(item))
                elif sub == 4 and isinstance(item, bytes):
                    alert.route_ids.extend(_text(v) for n, v in fields(item) if n == 5)
        elif number == 7 and isinstance(value, int):
            effect = value
        elif number == 8 and isinstance(value, bytes):
            alert.url = _translated(value, languages) or None
        elif number == 10 and isinstance(value, bytes):
            alert.header = _translated(value, languages).strip()
        elif number == 11 and isinstance(value, bytes):
            alert.description = _translated(value, languages).strip()
        elif number == 14 and isinstance(value, int):
            severity = value
    alert.level = SEVERITY_LEVELS.get(severity or 0) or GRAVE_EFFECTS.get(effect or 0, 1)
    return alert


@dataclass(slots=True)
class Feed:
    timestamp: int | None = None
    trip_updates: list[TripUpdate] = field(default_factory=list)
    alerts: list[RtAlert] = field(default_factory=list)


def parse_feed(data: bytes, languages: tuple[str, ...] = ("fr", "en")) -> Feed:
    """Trip updates and alerts of a FeedMessage (vehicle positions are skipped)."""
    # A few feeds (SNCB) send the message in its JSON form: no protobuf message starts with "{" (wire type 3). Only
    # spaces, tabs and CRs are skipped before it: a line feed (0x0a) is how every protobuf FeedMessage starts.
    if data.lstrip(b" \t\r")[:1] == b"{":
        return _parse_json(data, languages)
    feed = Feed()
    for number, value in fields(data):
        if number == 1 and isinstance(value, bytes):
            for sub, item in fields(value):
                if sub == 3 and isinstance(item, int):
                    feed.timestamp = item
        elif number == 2 and isinstance(value, bytes):
            entity_id = ""
            deleted = False
            trip: bytes | None = None
            alert: bytes | None = None
            for sub, item in fields(value):
                if sub == 1:
                    entity_id = _text(item)
                elif sub == 2:
                    deleted = bool(item)
                elif sub == 3 and isinstance(item, bytes):
                    trip = item
                elif sub == 5 and isinstance(item, bytes):
                    alert = item
            if deleted:
                continue
            if trip is not None:
                feed.trip_updates.append(_trip_update(trip))
            if alert is not None:
                feed.alerts.append(_alert(entity_id, alert, languages))
    return feed


class Correction:
    """What a trip update says about the stops of one run of a trip: a scheduled time, corrected.

    An update dated for another service day is ignored, as one that names no stop (a delay of the whole trip).
    """

    def __init__(self, update: TripUpdate | None, service_date: str = "") -> None:
        if update is not None and update.start_date and update.start_date != service_date:
            update = None
        self.update = update
        self._by_sequence: dict[int, StopTimeUpdate] = {}
        self._by_stop: dict[str, StopTimeUpdate] = {}
        if update is not None:
            for stu in update.stop_time_updates:
                if stu.stop_sequence is not None:
                    self._by_sequence.setdefault(stu.stop_sequence, stu)
                elif stu.stop_id:
                    self._by_stop.setdefault(stu.stop_id, stu)
        self._sequences = sorted(self._by_sequence)

    def at(
        self, stop_id: str, sequence: int, scheduled: datetime, *, arrival: bool = False
    ) -> tuple[datetime, bool] | None:
        """The time at the stop and whether it is real time; None when the trip is cancelled or skips the stop.

        `arrival` reads the arrival of the stop first (to alight there), else its departure (to board)."""
        update = self.update
        if update is None:
            return scheduled, False
        if update.relationship == TRIP_CANCELED:
            return None
        matched = self._by_sequence.get(sequence) or self._by_stop.get(stop_id)
        # The last update before the stop: its delay carries on to the stops after it, as the specification says.
        before = bisect_left(self._sequences, sequence)
        previous = self._by_sequence[self._sequences[before - 1]] if before else None
        if matched is not None and matched.relationship == STOP_SKIPPED:
            return None
        source = matched or previous
        if source is not None and source.relationship != STOP_NO_DATA:
            if matched is not None and (moment := _moment(matched, arrival)):
                return datetime.fromtimestamp(moment, UTC), True
            delay = _delay(source, arrival)
            if delay is not None:
                return scheduled + timedelta(seconds=delay), True
        elif update.delay is not None:
            return scheduled + timedelta(seconds=update.delay), True
        return scheduled, False


def _moment(stu: StopTimeUpdate, arrival: bool) -> int | None:
    return (stu.arrival_time or stu.departure_time) if arrival else (stu.departure_time or stu.arrival_time)


def _delay(stu: StopTimeUpdate, arrival: bool) -> int | None:
    first, second = (stu.arrival_delay, stu.departure_delay) if arrival else (stu.departure_delay, stu.arrival_delay)
    return first if first is not None else second


# ── The JSON form ───────────────────────────────────────────────────────────────────────────────────────────────────
# The protobuf JSON mapping: camelCase names (snake_case accepted), enums by number or by name, 64-bit numbers as
# strings, or as {"low", "high"} when the feed is written by protobuf.js.
TRIP_RELATIONSHIPS = {
    "SCHEDULED": 0,
    "ADDED": 1,
    "UNSCHEDULED": 2,
    "CANCELED": 3,
    "REPLACEMENT": 5,
    "DUPLICATED": 6,
    "DELETED": 7,
    "NEW": 8,
}
STOP_RELATIONSHIPS = {"SCHEDULED": 0, "SKIPPED": 1, "NO_DATA": 2, "UNSCHEDULED": 3}
SEVERITIES = {"UNKNOWN_SEVERITY": 1, "INFO": 2, "WARNING": 3, "SEVERE": 4}
EFFECTS = {
    "NO_SERVICE": 1,
    "REDUCED_SERVICE": 2,
    "SIGNIFICANT_DELAYS": 3,
    "DETOUR": 4,
    "ADDITIONAL_SERVICE": 5,
    "MODIFIED_SERVICE": 6,
    "OTHER_EFFECT": 7,
    "UNKNOWN_EFFECT": 8,
    "STOP_MOVED": 9,
    "NO_EFFECT": 10,
    "ACCESSIBILITY_ISSUE": 11,
}


def _get(message: Any, name: str) -> Any:
    """A field of a JSON message by its camelCase name, or its snake_case one."""
    if not isinstance(message, dict):
        return None
    if name in message:
        return message[name]
    return message.get("".join(f"_{c.lower()}" if c.isupper() else c for c in name))


def _number(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    if isinstance(value, dict) and "low" in value:
        low, high = _number(value.get("low")) or 0, _number(value.get("high")) or 0
        number = ((high & 0xFFFFFFFF) << 32) | (low & 0xFFFFFFFF)
        return number if value.get("unsigned") else _signed(number)
    return None


def _items(value: Any) -> list[Any]:
    """A repeated field: a list, or nothing when the feed wrote something else."""
    return value if isinstance(value, list) else []


def _enum(value: Any, names: dict[str, int]) -> int | None:
    return names.get(value) if isinstance(value, str) and value in names else _number(value)


def _json_text(value: Any) -> str | None:
    return None if value is None else str(value)


def _json_translated(value: Any, languages: tuple[str, ...]) -> str:
    found = [
        (str(_get(item, "language") or "").lower(), str(_get(item, "text") or ""))
        for item in _items(_get(value, "translation"))
        if isinstance(item, dict)
    ]
    for wanted in languages:
        for lang, text in found:
            if lang.split("-")[0] == wanted:
                return text
    return next((text for lang, text in found if not lang), found[0][1] if found else "")


def _json_event(value: Any) -> tuple[int | None, int | None]:
    return _number(_get(value, "time")), _number(_get(value, "delay"))


def _json_trip_update(value: dict[str, Any]) -> TripUpdate:
    descriptor = _get(value, "trip")
    trip = TripUpdate(
        trip_id=_json_text(_get(descriptor, "tripId")),
        route_id=_json_text(_get(descriptor, "routeId")),
        direction_id=_number(_get(descriptor, "directionId")),
        start_date=_json_text(_get(descriptor, "startDate")),
        relationship=_enum(_get(descriptor, "scheduleRelationship"), TRIP_RELATIONSHIPS) or 0,
        delay=_number(_get(value, "delay")),
    )
    for item in _items(_get(value, "stopTimeUpdate")):
        if not isinstance(item, dict):
            continue
        update = StopTimeUpdate(
            stop_sequence=_number(_get(item, "stopSequence")),
            stop_id=_json_text(_get(item, "stopId")),
            relationship=_enum(_get(item, "scheduleRelationship"), STOP_RELATIONSHIPS) or 0,
        )
        update.arrival_time, update.arrival_delay = _json_event(_get(item, "arrival"))
        update.departure_time, update.departure_delay = _json_event(_get(item, "departure"))
        trip.stop_time_updates.append(update)
    return trip


def _json_alert(entity_id: str, value: dict[str, Any], languages: tuple[str, ...]) -> RtAlert:
    alert = RtAlert(id=entity_id)
    for period in _items(_get(value, "activePeriod")):
        alert.periods.append((_number(_get(period, "start")), _number(_get(period, "end"))))
    for entity in _items(_get(value, "informedEntity")):
        if (route := _get(entity, "routeId")) is not None:
            alert.route_ids.append(str(route))
        if (stop := _get(entity, "stopId")) is not None:
            alert.stop_ids.append(str(stop))
        if (route := _get(_get(entity, "trip"), "routeId")) is not None:
            alert.route_ids.append(str(route))
    alert.url = _json_translated(_get(value, "url"), languages) or None
    alert.header = _json_translated(_get(value, "headerText"), languages).strip()
    alert.description = _json_translated(_get(value, "descriptionText"), languages).strip()
    severity = _enum(_get(value, "severityLevel"), SEVERITIES)
    effect = _enum(_get(value, "effect"), EFFECTS)
    alert.level = SEVERITY_LEVELS.get(severity or 0) or GRAVE_EFFECTS.get(effect or 0, 1)
    return alert


def _parse_json(data: bytes, languages: tuple[str, ...]) -> Feed:
    try:
        message = json.loads(data)
    except ValueError as err:
        raise DecodeError(f"Invalid JSON: {err}") from err
    if not isinstance(message, dict):
        raise DecodeError("The JSON feed is not a FeedMessage")
    feed = Feed(timestamp=_number(_get(_get(message, "header"), "timestamp")))
    for entity in _items(_get(message, "entity")):
        if not isinstance(entity, dict) or _get(entity, "isDeleted"):
            continue
        if isinstance(trip := _get(entity, "tripUpdate"), dict):
            feed.trip_updates.append(_json_trip_update(trip))
        if isinstance(alert := _get(entity, "alert"), dict):
            feed.alerts.append(_json_alert(str(_get(entity, "id") or ""), alert, languages))
    return feed
