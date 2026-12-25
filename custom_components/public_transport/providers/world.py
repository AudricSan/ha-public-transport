"""Any GTFS timetable of the world, found in the Mobility Database (https://mobilitydatabase.org).

The catalogue is one public CSV (no account): every feed the database knows, GTFS timetables and GTFS-RT feeds, each
real-time feed pointing at the timetable(s) it belongs to. A network is a timetable that downloads with no key; its
trip updates and service alerts come along when the database lists them, and are optional (a timetable alone still
gives the scheduled departures).

Some real-time feeds ask for a key (a header or a query parameter, e.g. SNCB's `bmc-partner-key`): the one typed at
setup is sent to those feeds only, never with the timetable download. Without a key they are left out.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any, ClassVar

import aiohttp

from .base import ProviderError, fold
from .countries import country_keywords, country_name
from .gtfs import GtfsNetwork, GtfsProvider

CATALOG_URL = "https://files.mobilitydatabase.org/feeds_v2.csv"
TIMEOUT = aiohttp.ClientTimeout(total=120)
# The file is about 3 MB: past this it is not the catalogue.
MAX_CATALOG_BYTES = 64 * 1024 * 1024
# What the database says of a feed that is in use (an empty status is taken as in use).
IN_USE = ("active", "")
# How a feed takes its key (urls.authentication_type): 1 in the query, 2 in a header; 0 or empty, no key.
KEY_IN = {"1": "query", "2": "header"}
# A provider name is sometimes the list of every operator of a country.
MAX_NAME = 90


def _name(provider: str, name: str) -> str:
    provider = provider if len(provider) <= MAX_NAME else provider[: MAX_NAME - 1].rstrip(" ,") + "…"
    return f"{provider} ({name})" if provider and name else provider or name


def networks_from_csv(text: str) -> list[GtfsNetwork]:
    """The networks of the catalogue: timetables with no key and their real-time feeds, by network id (mdb-1859…)."""
    rows = [
        row for row in csv.DictReader(io.StringIO(text.lstrip("﻿"), newline="")) if (row.get("status") or "") in IN_USE
    ]
    statics: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for row in rows:
        url = (row.get("urls.direct_download") or "").strip()
        if (
            row.get("data_type") == "gtfs"
            and row.get("id")
            and url.startswith(("http://", "https://"))
            and (row.get("urls.authentication_type") or "0") == "0"
            # The same file listed twice is one network.
            and url not in seen
        ):
            seen.add(url)
            statics[row["id"]] = row
    trip_updates: dict[str, dict[str, None]] = {key: {} for key in statics}
    alerts: dict[str, dict[str, None]] = {key: {} for key in statics}
    keyed: dict[str, dict[str, tuple[str, str]]] = {key: {} for key in statics}
    for row in rows:
        url = (row.get("urls.direct_download") or "").strip()
        kinds = (row.get("entity_type") or "").split("|")
        if row.get("data_type") != "gtfs_rt" or not url.startswith(("http://", "https://")):
            continue
        auth = (row.get("urls.authentication_type") or "0").strip()
        name = (row.get("urls.api_key_parameter_name") or "").strip()
        if auth != "0" and (auth not in KEY_IN or not name):
            continue
        # One feed may belong to several timetables (a region's, the bus-only one…).
        for reference in (row.get("static_reference") or "").split("|"):
            if reference not in statics:
                continue
            if "tu" in kinds:
                trip_updates[reference][url] = None
            if "sa" in kinds:
                alerts[reference][url] = None
            if auth != "0" and ({"tu", "sa"} & set(kinds)):
                keyed[reference][url] = (name, KEY_IN[auth])
    return sorted(
        (_network(row, tuple(trip_updates[key]), tuple(alerts[key]), keyed[key]) for key, row in statics.items()),
        key=lambda network: (fold(network.name), network.id),
    )


def _network(
    row: dict[str, str], tips: tuple[str, ...], alerts: tuple[str, ...], keyed: dict[str, tuple[str, str]]
) -> GtfsNetwork:
    """A network from its timetable row and the real-time feeds that point at it."""
    # One key per network: the feeds that ask for another way of sending it (rare) are left out.
    way = next(iter(keyed.values()), None)
    kept = {url for url, how in keyed.items() if how == way}
    left = set(keyed) - kept
    tips, alerts = tuple(u for u in tips if u not in left), tuple(u for u in alerts if u not in left)
    area = [(row.get(c) or "").strip() for c in ("location.municipality", "location.subdivision_name")]
    country = (row.get("location.country_code") or "").strip()
    # The country is shown by its English name, and found by any of its names or its code.
    area.append(country_name(country) if country else "")
    return GtfsNetwork(
        id=row["id"],
        name=_name((row.get("provider") or "").strip(), (row.get("name") or "").strip()) or row["id"],
        area=", ".join(dict.fromkeys(a for a in area if a)),
        keywords=country_keywords(country) if country else "",
        gtfs_url=row["urls.direct_download"].strip(),
        realtime_urls=tips,
        alerts_urls=alerts,
        # The bike-share systems come from the French catalogue only.
        bikes_urls=(),
        key_name=way[0] if way and kept else "",
        key_in=way[1] if way and kept else "",
        key_urls=tuple(u for u in (*tips, *alerts) if u in kept),
    )


async def fetch_world_catalog(
    session: aiohttp.ClientSession, executor: Callable[..., Awaitable[Any]] | None = None
) -> list[GtfsNetwork]:
    """Every network of the Mobility Database (the file is read in the executor: thousands of rows)."""
    try:
        async with session.get(CATALOG_URL, timeout=TIMEOUT) as resp:
            if resp.status >= 400:
                raise ProviderError(f"mobilitydatabase.org answered HTTP {resp.status}")
            body = await resp.read()
    except TimeoutError as err:
        raise ProviderError("Timeout while calling mobilitydatabase.org") from err
    except (aiohttp.ClientError, ValueError) as err:
        raise ProviderError(f"Cannot read the Mobility Database catalogue: {err}") from err
    if len(body) > MAX_CATALOG_BYTES:
        raise ProviderError("The Mobility Database catalogue is too large")
    try:
        if executor is None:
            return _parse(body)
        return await executor(_parse, body)
    except (csv.Error, ValueError, KeyError) as err:
        raise ProviderError(f"Unexpected Mobility Database catalogue: {err}") from err


def _parse(body: bytes) -> list[GtfsNetwork]:
    return networks_from_csv(body.decode("utf-8-sig", errors="replace"))


class WorldGtfsProvider(GtfsProvider):
    """A GTFS network of the Mobility Database, with the real time it lists (a key may be needed for it)."""

    id = "world_gtfs"
    name = "GTFS (world)"
    area = "Mobility Database"
    url = "https://mobilitydatabase.org"
    needs_network = True
    search_step = "world_search"
    api_key_mode = "optional"
    has_mobility = False
    refuses_key: ClassVar[bool] = True
    cache_prefix: ClassVar[str] = "world-"
    # SNCB (about 49 000 trips) is the largest timetable measured to be drawn within about 290 MB at the peak.
    map_trips: ClassVar[int | None] = 50_000

    def __init__(self, session: aiohttp.ClientSession, api_key: str | None = None, **kwargs: Any) -> None:
        super().__init__(session, api_key, **kwargs)
        if self.feed.key_urls and not self.api_key:
            # Not tried: the feeds that need a key answer nothing without it, and the timetable works on its own.
            keyed = set(self.feed.key_urls)
            self.feed = replace(
                self.feed,
                realtime_urls=tuple(u for u in self.feed.realtime_urls if u not in keyed),
                alerts_urls=tuple(u for u in self.feed.alerts_urls if u not in keyed),
            )

    @classmethod
    async def catalog(
        cls, session: aiohttp.ClientSession, executor: Callable[..., Awaitable[Any]] | None = None
    ) -> list[GtfsNetwork]:
        return await fetch_world_catalog(session, executor)

    def _auth(self, url: str, *, download: bool) -> tuple[dict[str, str], dict[str, str]]:
        # The key goes to the real-time feeds that ask for it, as the database says (never to the timetable).
        if download or not self.api_key or url not in self.feed.key_urls:
            return {}, {}
        if self.feed.key_in == "header":
            return {self.feed.key_name: self.api_key}, {}
        return {}, {self.feed.key_name: self.api_key}

    def _redact(self, text: str) -> str:
        return self._hide_key(text)

    def _cause(self, err: Exception) -> Exception | None:
        # The client's error holds the URL, hence a key sent in it: it is not kept as the cause of ours.
        return None if self.feed.key_in == "query" else err
