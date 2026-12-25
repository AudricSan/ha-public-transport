"""One coordinator per network: it asks for the departures of every configured stop of that network at once."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import journeys
from .const import (
    ALERTS_REFRESH,
    CONF_MAX_DEPARTURES,
    CONF_PAUSE,
    CONF_SCAN_INTERVAL,
    DEFAULT_MAX_JOURNEYS,
    DEFAULT_SCAN_INTERVAL,
    DEPARTED_GRACE,
    DOMAIN,
    LINES_REFRESH,
    MAX_NETWORK_ALERTS_PER_STOP,
    MIN_SCAN_INTERVAL,
)
from .providers import Alert, Departure, GtfsProvider, Line, Mobility, Provider, ProviderError, Stop
from .providers.base import by_level
from .providers.gtfs_rt import TripUpdate
from .providers.station_pages import StationPagesProvider

_LOGGER = logging.getLogger(__name__)
# Seconds between two counts of the pages of a network read.
PROGRESS_EVERY = 60

type PublicTransportConfigEntry = ConfigEntry[NetworkCoordinator | JourneyCoordinator | NetworkGroup]


@dataclass(slots=True)
class NetworkGroup:
    """What an entry of a whole network holds (`entry.runtime_data`): the shared coordinator of each of its companies,
    in the order of the companies."""

    coordinators: list[NetworkCoordinator]

    @property
    def providers(self) -> list[Provider]:
        return [coordinator.provider for coordinator in self.coordinators]


def paused(rules: dict[str, Any], now: datetime) -> bool:
    """Independent whole weekdays, inclusive local dates and a half-open daily time range."""
    if str(now.isoweekday()) in rules.get("days", ()):
        return True
    if rules.get("first") and rules["first"] <= now.date().isoformat() <= rules["last"]:
        return True
    if not rules.get("start"):
        return False
    start, end = rules["start"][:5], rules["end"][:5]
    clock = now.strftime("%H:%M")
    return start <= clock < end if start < end else clock >= start or clock < end


class NetworkCoordinator(DataUpdateCoordinator[dict[str, list[Departure]]]):
    """Departures by stop key for the stops of every config entry of one network, plus its lines and alerts.

    Each config entry is one stop. Polling the network once for all of them keeps within the open data quotas,
    however many stops are followed.
    """

    def __init__(self, hass: HomeAssistant, provider: Provider) -> None:
        # Shared by several config entries: attached to none of them.
        super().__init__(
            hass,
            _LOGGER,
            config_entry=None,
            name=f"{DOMAIN}_{provider.key}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.provider = provider
        self.stops: dict[str, Stop] = {}
        self._pauses: dict[str, dict[str, Any]] = {}
        self._intervals: dict[str, int] = {}
        self.lines: dict[str, Line] = {}
        self.alerts: list[Alert] = []
        # Bike-share stations and park-and-rides by key, fetched with the departures while an entry follows one.
        self.mobility: dict[str, Mobility] = {}
        # Whether the stations were fetched once (even none), and the error of their last fetch (sensors' `stale`).
        self.mobility_fetched = False
        self.mobility_error: ProviderError | None = None
        self._mobility_wanted: dict[str, list[str]] = {}
        self._lines_updated: datetime | None = None
        self._alerts_updated: datetime | None = None
        # Set while the network fails and the last departures are kept (sensor attributes `stale` / `last_error`).
        self.last_error: ProviderError | None = None
        # URL of the network's logo served with the card, when the integration ships one.
        self.logo: str | None = None
        # One update at a time: the first fetch of new stops, the polling and the refresh action share the network.
        self._lock = asyncio.Lock()
        self._fill: asyncio.Task[None] | None = None
        # The entries that asked for the whole network to be read (a company that publishes timetable pages).
        self._whole_network: set[str] = set()
        # The entries of a whole network (all the lines and stations of the company, no stop of their own).
        self._networks: set[str] = set()
        # The pages read and the pages known of the network, with the time it was told (a count costs a pass over the
        # pages: at most once a minute).
        self._progress: tuple[float, tuple[int, int]] | None = None

    def set_whole_network(self, entry_id: str, whole: bool) -> None:
        """An entry's option: the provider reads the company's whole network while any entry of it asks for it."""
        if whole:
            self._whole_network.add(entry_id)
        else:
            self._whole_network.discard(entry_id)
        if isinstance(self.provider, StationPagesProvider):
            self.provider.whole_network = bool(self._whole_network)

    def add_stop(self, entry_id: str, stop: Stop, interval: int, mobility: list[str] | None = None) -> None:
        self.stops[entry_id] = stop
        self._intervals[entry_id] = interval
        if mobility:
            self._mobility_wanted[entry_id] = list(mobility)
        else:
            self._mobility_wanted.pop(entry_id, None)
        self._apply_interval()

    def add_mobility(self, entry_id: str, interval: int, mobility: list[str]) -> None:
        """An entry of bike-share stations and park-and-rides alone, with no stop."""
        self._intervals[entry_id] = interval
        self._mobility_wanted[entry_id] = list(mobility)
        self._apply_interval()

    def add_network(self, entry_id: str, interval: int) -> None:
        """An entry of the company's whole network: its timetable is kept loaded (and, for a company read page by page,
        read on), with no stop to follow."""
        self._intervals[entry_id] = interval
        self._networks.add(entry_id)
        self._apply_interval()

    def remove_stop(self, entry_id: str) -> bool:
        """Forget an entry's stop (or stations, or whole network); True when no entry is left (the coordinator goes)."""
        self.stops.pop(entry_id, None)
        self._networks.discard(entry_id)
        self._pauses.pop(entry_id, None)
        self._intervals.pop(entry_id, None)
        self._mobility_wanted.pop(entry_id, None)
        self.set_whole_network(entry_id, False)
        self._apply_interval()
        return not self._intervals

    @property
    def entries(self) -> set[str]:
        """The entries that joined the network: its stops, its entries of stations alone and of the whole network."""
        return set(self._intervals)

    def missing_stops(self) -> bool:
        """Whether a followed stop has no departures fetched yet (or nothing was fetched at all)."""
        active = self._active()
        if not active:
            return False
        if self.data is None or any(stop.key not in self.data for key, stop in self.stops.items() if key in active):
            return True
        # An entry of the whole network has no stop: its first fetch is the timetable.
        if active.intersection(self._networks) and getattr(self.provider, "_static", None) is None:
            return True
        # Stations followed since the last update (an entry of stations alone joining the network): fetched now too.
        return (
            bool(active.intersection(self._mobility_wanted))
            and self.provider.has_mobility
            and not self.mobility_fetched
        )

    @callback
    def async_fetch_new_stops(self) -> None:
        """Fetch the stops not fetched yet, in the background: a network whose timetable takes long to read (a
        national GTFS) must not hold Home Assistant's start. The entities stay unavailable meanwhile."""
        if self._fill is None or self._fill.done():
            self._fill = self.hass.async_create_background_task(self._async_fill(), f"{self.name}_first_refresh")

    async def _async_fill(self) -> None:
        # Stops added while an update runs are fetched by the next one; a failure is left to the polling.
        for _ in range(3):
            if not self._intervals or not self.missing_stops():
                return
            await self.async_refresh()
            if not self.last_update_success:
                return

    async def async_shutdown(self) -> None:
        if self._fill is not None and not self._fill.done():
            self._fill.cancel()
        await super().async_shutdown()

    def set_pause(self, entry_id: str, rules: dict[str, Any]) -> None:
        self._pauses[entry_id] = rules
        self._apply_interval()

    def _active(self) -> set[str]:
        now = dt_util.now()
        return {key for key in self._intervals if not paused(self._pauses.get(key, {}), now)}

    def _apply_interval(self) -> None:
        seconds = min((self._intervals[key] for key in self._active()), default=DEFAULT_SCAN_INTERVAL)
        self.update_interval = timedelta(seconds=max(MIN_SCAN_INTERVAL, seconds))

    async def _async_update_data(self) -> dict[str, list[Departure]]:
        async with self._lock:
            return await self._async_update_locked()

    async def _async_update_locked(self) -> dict[str, list[Departure]]:
        active = self._active()
        self._apply_interval()
        if not active:
            self.last_error = None
            return self._fresh(self.data or {})
        stops = list({stop.key: stop for key, stop in self.stops.items() if key in active}.values())
        kept = {stop.key: (self.data or {}).get(stop.key, []) for key, stop in self.stops.items() if key not in active}
        self.provider.follow(stops)
        whole = bool(active.intersection(self._networks))
        try:
            await self._async_refresh_static(bool(stops), bool(active.intersection(self._mobility_wanted)), whole)
            if whole and isinstance(self.provider, GtfsProvider):
                # Cheap once loaded; for a company read page by page, each call reads on (with no stop, nothing else
                # would ever ask for the timetable again).
                await self.provider.timetable()
            # An entry of stations alone asks for no departures.
            departures = await self.provider.departures(stops) if stops else {}
        except ProviderError as err:
            if self.data is None:
                raise UpdateFailed(str(err)) from err
            # A quota or a timeout only delays the next update: keep the last departures meanwhile.
            _LOGGER.warning("%s update failed, keeping the last departures: %s", self.provider.network_name, err)
            self.last_error = err
            return self._fresh(self.data)
        self.last_error = None
        return self._fresh(kept | departures)

    async def _async_refresh_static(self, stops: bool, mobility: bool, whole: bool = False) -> None:
        """Line colors once a day (with a stop, or a whole network) and alerts every few minutes (only with a stop); a
        failure keeps the previous ones."""
        now = dt_util.utcnow()
        if not stops and not whole:
            pass
        elif not self.lines or self._lines_updated is None or now - self._lines_updated >= LINES_REFRESH:
            try:
                self.lines = await self.provider.lines()
                self._lines_updated = now
            except ProviderError as err:
                if not self.lines:
                    raise
                _LOGGER.debug("Could not refresh the %s lines: %s", self.provider.network_name, err)
        if stops and (self._alerts_updated is None or now - self._alerts_updated >= ALERTS_REFRESH):
            try:
                self.alerts = await self.provider.alerts()
                self._alerts_updated = now
            except ProviderError as err:
                _LOGGER.debug("Could not refresh the %s alerts: %s", self.provider.network_name, err)
        # Bikes and free spaces move as fast as the departures: fetched at every update, only while followed.
        if mobility and self.provider.has_mobility:
            try:
                self.mobility = {m.key: m for m in await self.provider.mobility()}
                self.mobility_fetched = True
                self.mobility_error = None
            except ProviderError as err:
                # The last figures are kept, flagged stale on the sensors. A network of stations alone has nothing
                # else: the update fails (unavailable at first, then `last_error`, as for the departures).
                self.mobility_error = err
                if not stops:
                    raise
                _LOGGER.warning("%s stations not updated, keeping the last ones: %s", self.provider.network_name, err)

    def stations(self) -> int | None:
        """The number of stations of the timetable in memory (None until it is loaded)."""
        static = getattr(self.provider, "_static", None)
        return None if static is None else len(static.stops)

    def pages_progress(self) -> tuple[int, int] | None:
        """For a company read page by page: the pages of its network read, and the pages of it known (None for any
        other company). Counted at most once a minute."""
        provider = self.provider
        if not isinstance(provider, StationPagesProvider):
            return None
        if self._progress is None or time.monotonic() - self._progress[0] >= PROGRESS_EVERY:
            usable = provider._store().usable(time.time())
            pages = provider._network_pages(usable)
            self._progress = (time.monotonic(), (len(pages & usable.keys()), len(pages)))
        return self._progress[1]

    @staticmethod
    def _fresh(departures: dict[str, list[Departure]]) -> dict[str, list[Departure]]:
        """Without the departures already gone (kept data gets older at each failed update)."""
        limit = dt_util.utcnow() - DEPARTED_GRACE
        return {key: [d for d in items if d.departure >= limit] for key, items in departures.items()}

    def departures_for(self, stop: Stop, line_ids: list[str] | None = None) -> list[Departure]:
        limit = dt_util.utcnow() - DEPARTED_GRACE
        items = (self.data or {}).get(stop.key, [])
        return [d for d in items if d.departure >= limit and (not line_ids or d.line_id in line_ids)]

    def mobility_for(self, keys: list[str]) -> list[Mobility]:
        """The followed stations that the network still lists, in the order chosen."""
        return [self.mobility[key] for key in keys if key in self.mobility]

    def alerts_for(self, line_ids: list[str]) -> list[Alert]:
        """Alerts on these lines, plus the network-wide ones (naming no line), capped so a noisy feed that
        broadcasts every disruption network-wide cannot bury a stop under hundreds of them. Line-scoped
        alerts are always kept; the gravest network-wide ones survive the cap (self.alerts is level-ordered)."""
        return select_alerts(self.alerts, line_ids)


def select_alerts(alerts: list[Alert], line_ids: list[str]) -> list[Alert]:
    """The level-ordered alerts that name one of these lines, and the first few that name none."""
    wanted = set(line_ids)
    result: list[Alert] = []
    network_wide = 0
    for alert in alerts:
        if alert.line_ids:
            if wanted.intersection(alert.line_ids):
                result.append(alert)
        elif network_wide < MAX_NETWORK_ALERTS_PER_STOP:
            result.append(alert)
            network_wide += 1
    return result


class JourneyCoordinator(DataUpdateCoordinator[list[journeys.Journey]]):
    """The next journeys of one config entry, from a station to another, over the networks of its companies.

    It has its own coordinator, as an entry has its own pair of stations: the timetables are the ones the GTFS
    providers share (read once per file), the real time of every network is fetched at each update.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        providers: list[GtfsProvider],
        origin: journeys.Place,
        destination: journeys.Place,
    ) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{origin.name}_{destination.name}",
            update_interval=timedelta(seconds=max(MIN_SCAN_INTERVAL, interval)),
        )
        self.providers = providers
        self.origin = origin
        self.destination = destination
        self.limit = int(entry.options.get(CONF_MAX_DEPARTURES, DEFAULT_MAX_JOURNEYS))
        self.pause: dict[str, Any] = entry.options.get(CONF_PAUSE, {})
        # The lines of every network (by `<network key>|<route id>`) and the alerts that concern them.
        self.lines: dict[str, Line] = {}
        self.alerts: list[Alert] = []
        # Set while an update fails and the last journeys are kept (sensor attributes `stale` / `last_error`).
        self.last_error: ProviderError | None = None
        # URL of the logo of the network, when there is one network and the integration ships its logo.
        self.logo: str | None = None
        self._timetable_updated: datetime | None = None
        self._alerts_updated: datetime | None = None
        # One update at a time: the first load, the polling and the refresh action share the timetables.
        self._lock = asyncio.Lock()
        self._fill: asyncio.Task[None] | None = None

    @property
    def network_names(self) -> dict[str, str]:
        """The name of each company's network, by network key."""
        return {provider.key: provider.network_name for provider in self.providers}

    @property
    def attribution(self) -> str:
        """The credit of every network used, each once."""
        return " | ".join(dict.fromkeys(provider.attribution for provider in self.providers))

    @property
    def title(self) -> str:
        return f"{self.origin.name} → {self.destination.name}"

    def redact(self, text: str) -> str:
        """A message without the key of any provider (a message may quote an address)."""
        for provider in self.providers:
            text = provider.redact(text)
        return text

    @callback
    def async_load_first(self) -> None:
        """Load the journeys in the background: reading the timetables of several networks takes a few seconds, and
        Home Assistant's start does not wait. The entities stay unavailable meanwhile."""
        if self._fill is None or self._fill.done():
            self._fill = self.hass.async_create_background_task(self.async_refresh(), f"{self.name}_first_refresh")

    async def async_shutdown(self) -> None:
        if self._fill is not None and not self._fill.done():
            self._fill.cancel()
        await super().async_shutdown()

    async def _async_update_data(self) -> list[journeys.Journey]:
        async with self._lock:
            return await self._async_update_locked()

    async def _async_update_locked(self) -> list[journeys.Journey]:
        if paused(self.pause, dt_util.now()):
            self.last_error = None
            return self.fresh(self.data or [])
        try:
            networks = await self._networks()
            updates = await self._updates()
            await self._refresh_alerts()
            found = await self.hass.async_add_executor_job(
                partial(
                    journeys.plan,
                    networks,
                    updates,
                    self.origin.stops,
                    self.destination.stops,
                    dt_util.now(),
                    count=self.limit,
                )
            )
        except ProviderError as err:
            # Told and logged without the key, whatever the provider's message holds.
            clean = type(err)(self.redact(str(err)))
            if self.data is None:
                raise UpdateFailed(str(clean)) from None
            # A quota or a timeout only delays the next update: keep the last journeys that are still to come.
            _LOGGER.warning("Journey %s update failed, keeping the last journeys: %s", self.title, clean)
            self.last_error = clean
            return self.fresh(self.data)
        self.last_error = None
        return found

    async def _networks(self) -> list[journeys.Network]:
        """The networks as the engine reads them: the timetable of each provider (a newer one once a day)."""
        now = dt_util.utcnow()
        daily = self._timetable_updated is None or now - self._timetable_updated >= LINES_REFRESH
        # The pages a journey needs are told once a day, with the timetables that tell where it may change.
        scope = (self.origin, self.destination) if daily else None
        networks, self.lines = await load_networks(self.hass, self.providers, refresh=daily, scope=scope)
        if daily:
            self._timetable_updated = now
        return networks

    async def _updates(self) -> dict[str, dict[str, TripUpdate]]:
        """The real-time trip updates of each network; one that fails is read from its timetable alone."""
        updates: dict[str, dict[str, TripUpdate]] = {}
        for provider in self.providers:
            try:
                updates[provider.key] = await provider.trip_updates()
            except ProviderError as err:
                _LOGGER.debug("%s real time unavailable, timetable only: %s", provider.network_name, err)
        return updates

    async def _refresh_alerts(self) -> None:
        """The alerts of every network every few minutes; a network that fails keeps its previous ones."""
        now = dt_util.utcnow()
        if self._alerts_updated is not None and now - self._alerts_updated < ALERTS_REFRESH:
            return
        found: list[Alert] = []
        for provider in self.providers:
            try:
                # Told apart from the alerts of the other networks: their ids and lines under the network's key.
                found.extend(
                    replace(a, id=f"{provider.key}|{a.id}", line_ids=tuple(f"{provider.key}|{r}" for r in a.line_ids))
                    for a in await provider.alerts()
                )
            except ProviderError as err:
                _LOGGER.debug("Could not refresh the %s alerts: %s", provider.network_name, err)
                found.extend(a for a in self.alerts if a.id.startswith(f"{provider.key}|"))
        self.alerts = by_level(found)
        self._alerts_updated = now

    @staticmethod
    def fresh(found: list[journeys.Journey]) -> list[journeys.Journey]:
        """Without the journeys already gone (kept data gets older at each failed update)."""
        limit = dt_util.now() - DEPARTED_GRACE
        return [journey for journey in found if journey.departure >= limit]

    def journeys_now(self) -> list[journeys.Journey]:
        return self.fresh(self.data or [])

    def alerts_for(self, line_ids: list[str]) -> list[Alert]:
        """The alerts on these lines (by `<network key>|<route id>`), and the network-wide ones of their networks."""
        networks = {line_id.partition("|")[0] for line_id in line_ids}
        ridden = [a for a in self.alerts if a.line_ids or a.id.partition("|")[0] in networks]
        return select_alerts(ridden, line_ids) if line_ids else []


async def scope_journey(
    hass: HomeAssistant, providers: list[GtfsProvider], origin: journeys.Place, destination: journeys.Place
) -> list[StationPagesProvider]:
    """Tell the providers that read their timetable page by page which pages a journey needs (returns them).

    The ways between the stations, and where a journey may change to another company (the stops of the page-by-page
    network a walk away from a stop of the other timetables, which are loaded first)."""
    readers = [provider for provider in providers if isinstance(provider, StationPagesProvider)]
    if readers:
        statics = [await provider.timetable() for provider in providers if provider not in readers]
        for reader in readers:
            ends = [{stop for network, stop in place.stops if network == reader.key} for place in (origin, destination)]
            near = await hass.async_add_executor_job(journeys.gateways, reader.station_points(), statics)
            reader.journey_scope(ends[0], ends[1], near)
    return readers


async def load_networks(
    hass: HomeAssistant,
    providers: list[GtfsProvider],
    *,
    refresh: bool = False,
    scope: tuple[journeys.Place, journeys.Place] | None = None,
) -> tuple[list[journeys.Network], dict[str, Line]]:
    """The networks of the providers as the engine reads them, and their lines by `<network key>|<route id>`.

    `refresh` fetches a newer timetable when the one on disk is a day old (the timetable is shared with the stops).
    `scope` (the journey's two stations) tells the providers that read page by page which pages it needs."""
    if scope is not None:
        await scope_journey(hass, providers, *scope)
    networks = []
    lines: dict[str, Line] = {}
    for provider in providers:
        static = await provider.timetable(refresh=refresh)
        version = await hass.async_add_executor_job(static.zip_version)
        zone = dt_util.get_time_zone(static.timezone) or dt_util.get_default_time_zone()
        networks.append(journeys.network_for(provider.key, provider.network_name, static, zone, version))
        lines.update({f"{provider.key}|{route}": line for route, line in static.lines.items()})
    return networks, lines
