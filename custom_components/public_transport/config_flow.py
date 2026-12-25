"""Config flow: network, stop search, stop, lines. One config entry per stop; on a network that publishes them, an
entry of bike-share stations and park-and-rides alone instead (one per network); on a provider whose networks
combine, an entry of a journey from a station to another instead (companies, departure, arrival), or an entry of
the whole network of the companies chosen (every line and station, for the map)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_API_KEY
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.location import distance as geo_distance

from . import entry_stop, is_journey_entry, is_mobility_entry, is_network_entry, journeys, provider_options
from .alert_flow import AlertOptionsMixin
from .const import (
    CONF_ALERT_SOURCES,
    CONF_COMPANIES,
    CONF_DESTINATION,
    CONF_KIND,
    CONF_LINES,
    CONF_MAX_DEPARTURES,
    CONF_MOBILITY,
    CONF_MOBILITY_NAMES,
    CONF_MODE,
    CONF_NETWORK,
    CONF_ORIGIN,
    CONF_PAUSE,
    CONF_PROVIDER,
    CONF_QUERY,
    CONF_SCAN_INTERVAL,
    CONF_STOP,
    CONF_STOP_CITY,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    CONF_WHOLE_NETWORK,
    DEFAULT_MAX_DEPARTURES,
    DEFAULT_MAX_JOURNEYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    KIND_JOURNEY,
    KIND_MOBILITY,
    KIND_NETWORK,
    MAX_JOURNEYS,
    MAX_MOBILITY_CHOICES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    MOBILITY_RADIUS,
)
from .coordinator import load_networks, scope_journey
from .providers import (
    PROVIDERS,
    GtfsNetwork,
    GtfsProvider,
    Line,
    Mobility,
    Provider,
    ProviderAuthError,
    ProviderError,
    Stop,
    create_provider,
    journey_networks,
    search_networks,
)
from .providers.station_pages import StationPagesProvider

CONF_LINE_NAMES = "line_names"
MAX_LISTED_STATIONS = 60
CONF_STATION = "station"
# Stations listed after a search, at most; and the lines named in the label of one, enough to tell stations apart.
MAX_STATIONS = 60
MAX_STATION_LINES = 6
# The addresses of a GTFS added by its URL.
_WORLD_URL_FIELDS = ("gtfs_url", "realtime_url", "alerts_url")


def _has_http_scheme(text: str) -> bool:
    return text.lower().startswith(("http://", "https://"))


def _is_http_url(text: str) -> bool:
    """An address in http or https, with a host."""
    return _has_http_scheme(text) and bool(urlsplit(text).hostname)


# Networks listed after a search, at most (the French catalogue has fewer; the world one has thousands).
MAX_NETWORKS_LISTED = 300
PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# The update interval of an entry (a stop, or stations alone).
_INTERVAL = NumberSelector(
    NumberSelectorConfig(
        min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL, step=10, unit_of_measurement="s", mode=NumberSelectorMode.BOX
    )
)


def _line_label(line: Line) -> str:
    return f"{line.short_name} — {line.long_name}" if line.long_name else line.short_name


def _stations_selector(stations: dict[str, tuple[str, str]]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=key, label=label) for key, (_, label) in stations.items()],
            multiple=True,
            # A big bike-share system has hundreds of stations: a field to type in, rather than endless check boxes.
            mode=SelectSelectorMode.LIST if len(stations) <= MAX_LISTED_STATIONS else SelectSelectorMode.DROPDOWN,
        )
    )


def _station_label(kind: str, name: str) -> str:
    return f"P+R {name}" if kind == "park" else name


def _all_stations(
    stations: list[Mobility], followed: list[str] | None = None, names: dict[str, str] | None = None
) -> dict[str, tuple[str, str]]:
    """(name, label) by key of every station of the network: the park-and-rides, then the bike-share stations, each
    by name; a followed station the network does not list (now or offline) stays, under the name it was chosen with."""
    ranked = sorted(stations, key=lambda s: (s.kind != "park", s.name.lower()))
    choices = {s.key: (s.name, _station_label(s.kind, s.name)) for s in ranked}
    for key in followed or []:
        kind, _, ident = key.partition(":")
        name = (names or {}).get(key, ident)
        choices.setdefault(key, (name, _station_label(kind, name)))
    return choices


def _lines_selector(lines: list[Line]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=line.id, label=_line_label(line)) for line in lines],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )


class PublicTransportConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a stop of a network."""

    VERSION = 1

    def __init__(self) -> None:
        self._provider_id: str = ""
        self._api_key: str | None = None
        self._stops: dict[str, Stop] = {}
        self._hints: dict[str, tuple[list[str], list[str]]] = {}
        self._stop: Stop | None = None
        self._lines: list[Line] = []
        # The networks each generic provider offers, asked once per flow.
        self._catalogs: dict[str, list[GtfsNetwork]] = {}
        self._networks: dict[str, GtfsNetwork] = {}
        self._network: GtfsNetwork | None = None
        self._network_query = ""
        self._download: asyncio.Task[None] | None = None
        self._progress_shown = False
        self._provider_instance: Provider | None = None
        self._stations: dict[str, tuple[str, str]] = {}
        # A provider whose networks combine: what the user chose to follow ("station", "journey" or "network"; None: not
        # yet).
        self._branch: str | None = None
        self._companies: list[tuple[type[Provider], GtfsNetwork]] = []
        self._journey_providers: list[GtfsProvider] = []
        # Every station of the companies, those a search found (by their number), and the departure chosen.
        self._all_stations: list[journeys.Station] | None = None
        self._matches: dict[str, journeys.Station] = {}
        self._origin: journeys.Station | None = None
        self._destination: journeys.Station | None = None

    def _provider(self) -> Provider:
        """One provider for the whole flow: a generic one keeps the timetable it read for the next steps."""
        if self._provider_instance is None:
            network = self._network.as_dict() if self._network else None
            self._provider_instance = create_provider(
                self._provider_id,
                async_get_clientsession(self.hass),
                self._api_key,
                **provider_options(self.hass, network),
            )
        return self._provider_instance

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input[CONF_PROVIDER] != self._provider_id:
                self._branch = None
            self._provider_id = user_input[CONF_PROVIDER]
            self._api_key = (user_input.get(CONF_API_KEY) or "").strip() or None
            self._provider_instance = None
            cls = PROVIDERS[self._provider_id]
            if cls.api_key_mode == "required" and not self._api_key:
                return self._user_form({CONF_API_KEY: "api_key_required"})
            # The key typed again after it was missing or refused: back to the branch the user had chosen.
            if cls.journeys and self._branch != "station":
                branches = {"journey": self.async_step_journey, "network": self.async_step_network_entry}
                return await branches.get(self._branch or "", self.async_step_scope)()
            return await self._async_follow(cls)
        return self._user_form({})

    async def _async_follow(self, cls: type[Provider]) -> ConfigFlowResult:
        """What follows the choice of a network's provider, to follow the departures of one stop."""
        if cls.networks:
            return await self.async_step_operator()
        if cls.needs_network:
            return await getattr(self, f"async_step_{cls.search_step}")()
        if cls.has_mobility:
            return await self.async_step_kind()
        return await self.async_step_search()

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A provider whose networks combine: the departures at a station, a journey from one to another, or the whole
        network of some companies."""
        return self.async_show_menu(step_id="scope", menu_options=["station", "journey", "network_entry"])

    async def async_step_station(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._branch = "station"
        return await self._async_follow(PROVIDERS[self._provider_id])

    async def async_step_journey(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The companies a journey may use: their trains, and the changes from one company's to another's."""
        self._branch = "journey"
        return await self._async_companies("journey", user_input, [f"{c.id}:{n.id}" for c, n in self._companies])

    async def async_step_network_entry(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The companies whose whole network is followed: every line and station of each. A provider with a single
        network (Seibu, JR East...) has it ticked, as the choice of the first step."""
        self._branch = "network"
        ticked = [f"{c.id}:{n.id}" for c, n in self._companies]
        if not ticked:
            mine = [f"{c.id}:{n.id}" for c, n in journey_networks() if c.id == self._provider_id]
            ticked = mine if len(mine) == 1 else []
        return await self._async_companies("network_entry", user_input, ticked)

    async def _async_companies(
        self, step_id: str, user_input: dict[str, Any] | None, ticked: list[str]
    ) -> ConfigFlowResult:
        """The choice of the companies (of a journey, or of a whole network), then the download of their timetables."""
        choices = {f"{cls.id}:{network.id}": (cls, network) for cls, network in journey_networks()}
        errors: dict[str, str] = {}
        if user_input is not None:
            picked = [key for key in dict.fromkeys(user_input.get(CONF_COMPANIES) or []) if key in choices]
            if not picked:
                errors[CONF_COMPANIES] = "no_company_selected"
            else:
                self._companies = [choices[key] for key in picked]
                if not self._api_key and any(cls.network_needs_key(network) for cls, network in self._companies):
                    return self._user_form({CONF_API_KEY: "api_key_required"})
                if self._branch == "network":
                    # Refused before anything is downloaded.
                    await self.async_set_unique_id(self._network_id())
                    self._abort_if_unique_id_configured(error="network_configured")
                self._journey_providers = []
                self._all_stations = None
                self._download = None
                return await self.async_step_download()
        options = [
            SelectOptionDict(value=key, label=_operator_label(cls, network)) for key, (cls, network) in choices.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_COMPANIES, default=ticked): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
                )
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_kind(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A network that also publishes them: a stop's departures, or bike-share stations and park-and-rides alone."""
        # The timetable of a generic network is only downloaded for a stop.
        departures = "download" if self._network else "search"
        return self.async_show_menu(step_id="kind", menu_options=[departures, "mobility"])

    def _user_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        options = [
            SelectOptionDict(value=cls.id, label=f"{cls.name} — {cls.area}")
            for cls in sorted(PROVIDERS.values(), key=lambda c: (c.needs_network, c.name.lower()))
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_PROVIDER, default=self._provider_id or "star"): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                ),
                vol.Optional(CONF_API_KEY): PASSWORD,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_network_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A generic provider: find the network in the national catalogue."""
        return await self._network_search("network_search", user_input)

    async def async_step_world_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The world GTFS provider: find the network in the Mobility Database."""
        return await self._network_search("world_search", user_input)

    async def _network_search(self, step_id: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._network_query = user_input[CONF_QUERY].strip()
            if step_id == "world_search" and _has_http_scheme(self._network_query):
                # A network the catalogue does not have: its address is typed, the catalogue is not read.
                return await self.async_step_world_url()
            cls = PROVIDERS[self._provider_id]
            assert issubclass(cls, GtfsProvider)
            try:
                if self._provider_id not in self._catalogs:
                    self._catalogs[self._provider_id] = await cls.catalog(
                        async_get_clientsession(self.hass), self.hass.async_add_executor_job
                    )
            except ProviderError:
                errors["base"] = "cannot_connect"
            else:
                found = search_networks(self._catalogs[self._provider_id], self._network_query)
                if not found:
                    errors[CONF_QUERY] = "no_network_found"
                else:
                    # A long list is no use in a drop-down: the first ones, the query to narrow down for the others.
                    self._networks = {n.id: n for n in found[:MAX_NETWORKS_LISTED]}
                    return await self.async_step_network()
        schema = vol.Schema({vol.Required(CONF_QUERY, default=self._network_query): TextSelector()})
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_world_url(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A GTFS (and its GTFS-RT feeds) by its URL: a network the Mobility Database does not list."""
        errors: dict[str, str] = {}
        values = user_input or {"gtfs_url": self._network_query}
        if user_input is not None:
            urls = {field: str(user_input.get(field) or "").strip() for field in _WORLD_URL_FIELDS}
            errors = {field: "invalid_url" for field, url in urls.items() if url and not _is_http_url(url)}
            if not urls["gtfs_url"]:
                errors["gtfs_url"] = "invalid_url"
            if not errors:
                realtime, alerts = urls["realtime_url"], urls["alerts_url"]
                network = GtfsNetwork(
                    id="url-" + hashlib.sha1(urls["gtfs_url"].encode()).hexdigest()[:12],
                    name=str(user_input.get("name") or "").strip() or urlsplit(urls["gtfs_url"]).hostname or "",
                    area="",
                    gtfs_url=urls["gtfs_url"],
                    realtime_urls=(realtime,) if realtime else (),
                    alerts_urls=(alerts,) if alerts else (),
                    bikes_urls=(),
                )
                self._networks = {network.id: network}
                return await self.async_step_network({CONF_NETWORK: network.id})

        def suggest(field: str) -> dict[str, str]:
            return {"suggested_value": str(values.get(field) or "")}

        url_selector = TextSelector(TextSelectorConfig(type=TextSelectorType.URL))
        schema = vol.Schema(
            {
                vol.Optional("name", description=suggest("name")): TextSelector(),
                vol.Required("gtfs_url", description=suggest("gtfs_url")): url_selector,
                vol.Optional("realtime_url", description=suggest("realtime_url")): url_selector,
                vol.Optional("alerts_url", description=suggest("alerts_url")): url_selector,
            }
        )
        return self.async_show_form(step_id="world_url", data_schema=schema, errors=errors)

    async def async_step_operator(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A provider with its own list of networks: pick one, with no search and no request."""
        cls = PROVIDERS[self._provider_id]
        if user_input is not None:
            network = next(n for n in cls.networks if n.id == user_input[CONF_NETWORK])
            if cls.network_needs_key(network) and not self._api_key:
                return self._user_form({CONF_API_KEY: "api_key_required"})
            self._network = network
            self._provider_instance = None
            self._download = None
            return await self.async_step_download()
        options = [SelectOptionDict(value=n.id, label=_operator_label(cls, n)) for n in cls.networks]
        schema = vol.Schema(
            {
                vol.Required(CONF_NETWORK): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="operator", data_schema=schema)

    async def async_step_network(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._network = self._networks[user_input[CONF_NETWORK]]
            self._provider_instance = None
            self._stations = {}
            self._download = None
            if self._network.bikes_urls:
                return await self.async_step_kind()
            return await self.async_step_download()
        options = [SelectOptionDict(value=n.id, label=n.label) for n in self._networks.values()]
        schema = vol.Schema(
            {
                vol.Required(CONF_NETWORK): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(
            step_id="network", data_schema=schema, description_placeholders={"query": self._network_query}
        )

    async def async_step_download(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The network's timetable is downloaded and read once (it can take a minute for a big network)."""
        if self._download is None:
            self._download = self.hass.async_create_task(self._prepare(), f"{DOMAIN}_timetable")
            self._progress_shown = False
        if not self._download.done():
            self._progress_shown = True
            return self.async_show_progress(
                step_id="download",
                progress_action="download",
                progress_task=self._download,
                description_placeholders={"network": ", ".join(p.network_name for p in self._downloaded())},
            )
        error = self._download.exception()
        if error is not None:
            self._download = None
        # A key refused: back to the first step, where it is typed.
        refused = isinstance(error, ProviderAuthError)
        # The stop search, the search of the departure station of a journey, or the entry of a whole network.
        step = {"journey": "origin_search", "network": "create_network"}.get(self._branch or "", "search")
        if not self._progress_shown:
            # Done before any progress was shown (eager tasks, timetable already on disk): no progress step to close.
            if error is None:
                return await getattr(self, f"async_step_{step}")()
            return await self.async_step_download_auth() if refused else self.async_abort(reason="cannot_connect")
        if error is None:
            return self.async_show_progress_done(next_step_id=step)
        return self.async_show_progress_done(next_step_id="download_auth" if refused else "download_failed")

    def _downloaded(self) -> list[Provider]:
        """The providers whose timetable the flow downloads: the network's, or one for each company of a journey or of
        a whole network."""
        if self._branch not in ("journey", "network"):
            return [self._provider()]
        if not self._journey_providers:
            session = async_get_clientsession(self.hass)
            for cls, network in self._companies:
                provider = create_provider(
                    cls.id, session, self._api_key, **provider_options(self.hass, network.as_dict())
                )
                if isinstance(provider, GtfsProvider):
                    self._journey_providers.append(provider)
        return list(self._journey_providers)

    async def _prepare(self) -> None:
        providers = self._downloaded()
        if len(providers) == 1:
            return await providers[0].prepare()
        results = await asyncio.gather(*(p.prepare() for p in providers), return_exceptions=True)
        errors = [result for result in results if isinstance(result, Exception)]
        if errors:
            # A key refused comes first: it is typed on the first step.
            raise next((e for e in errors if isinstance(e, ProviderAuthError)), errors[0])

    async def async_step_download_failed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_abort(reason="cannot_connect")

    async def async_step_download_auth(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._user_form({"base": "invalid_auth"})

    async def async_step_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        query = ""
        if user_input is not None:
            query = user_input[CONF_QUERY].strip()
            provider = self._provider()
            try:
                stops = await provider.search_stops(query)
                hints = await _hints(provider, stops)
            except ProviderAuthError:
                # The key is typed on the first step: back there to fix it.
                return self._user_form({"base": "invalid_auth"})
            except ProviderError:
                errors["base"] = "cannot_connect"
            else:
                if not stops:
                    errors[CONF_QUERY] = "no_stop_found"
                else:
                    self._stops = {stop.key: stop for stop in stops}
                    self._hints = hints
                    return await self.async_step_stop()
        schema = vol.Schema({vol.Required(CONF_QUERY, default=query): TextSelector()})
        return self.async_show_form(
            step_id="search",
            data_schema=schema,
            errors=errors,
            description_placeholders={"network": self._provider().network_name},
        )

    async def async_step_origin_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._station_search("origin", user_input)

    async def async_step_destination_search(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._station_search("destination", user_input)

    async def _station_search(self, side: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        """Find a station of the companies by its name (one choice for the stops of the same name close together)."""
        errors: dict[str, str] = {}
        query = ""
        if user_input is not None:
            query = user_input[CONF_QUERY].strip()
            try:
                if self._all_stations is None:
                    statics = [(p.key, await p.timetable()) for p in self._journey_providers]
                    self._all_stations = await self.hass.async_add_executor_job(journeys.station_groups, statics)
            except ProviderError:
                errors["base"] = "cannot_connect"
            found = journeys.search_stations(self._all_stations or [], query)[:MAX_STATIONS]
            if not found and not errors:
                errors[CONF_QUERY] = "no_stop_found"
            elif found:
                self._matches = {str(number): station for number, station in enumerate(found)}
                return await getattr(self, f"async_step_{side}")()
        schema = vol.Schema({vol.Required(CONF_QUERY, default=query): TextSelector()})
        return self.async_show_form(
            step_id=f"{side}_search",
            data_schema=schema,
            errors=errors,
            description_placeholders={"origin": self._origin.name if self._origin else ""},
        )

    async def async_step_origin(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._origin = self._matches[user_input[CONF_STATION]]
            return await self.async_step_destination_search()
        return self._station_form("origin", {})

    async def async_step_destination(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._origin is not None:
            station = self._matches[user_input[CONF_STATION]]
            if set(station.stops) & set(self._origin.stops):
                errors["base"] = "same_station"
            else:
                await self.async_set_unique_id(self._journey_id(self._origin, station))
                self._abort_if_unique_id_configured(error="journey_configured")
                self._destination = station
                if any(isinstance(p, StationPagesProvider) for p in self._journey_providers):
                    # A company read page by page: the pages this journey needs are read first, with a progress.
                    self._download = None
                    return await self.async_step_pages()
                return await self._check_journey(station, errors)
        return self._station_form("destination", errors)

    async def _check_journey(self, destination: journeys.Station, errors: dict[str, str]) -> ConfigFlowResult:
        assert self._origin is not None
        errors.update(await self._journey_errors(self._origin, destination))
        if not errors:
            return self._create_journey(self._origin, destination)
        return self._station_form("destination", errors)

    async def async_step_pages(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The pages of a company read page by page that the journey needs, from its website, one at a time."""
        if self._download is None:
            self._download = self.hass.async_create_task(self._read_pages(), f"{DOMAIN}_pages")
            self._progress_shown = False
        if not self._download.done():
            self._progress_shown = True
            readers = [p.network_name for p in self._journey_providers if isinstance(p, StationPagesProvider)]
            return self.async_show_progress(
                step_id="pages",
                progress_action="pages",
                progress_task=self._download,
                description_placeholders={"network": ", ".join(readers)},
            )
        if not self._progress_shown:
            return await self.async_step_checked()
        return self.async_show_progress_done(next_step_id="checked")

    async def async_step_checked(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The pages are read (or could not be): the journey is checked, and the entry made."""
        error = self._download.exception() if self._download is not None else None
        self._download = None
        if error is not None or self._destination is None:
            return self._station_form("destination", {"base": "cannot_connect"})
        return await self._check_journey(self._destination, {})

    async def _read_pages(self) -> None:
        assert self._origin is not None and self._destination is not None
        origin, destination = (journeys.Place(s.name, s.stops) for s in (self._origin, self._destination))
        for reader in await scope_journey(self.hass, self._journey_providers, origin, destination):
            await reader.read_pages()

    def _station_form(self, side: str, errors: dict[str, str]) -> ConfigFlowResult:
        names = {p.key: p.network_name for p in self._journey_providers}
        options = [
            SelectOptionDict(value=number, label=_journey_station_label(station, names))
            for number, station in self._matches.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_STATION): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(
            step_id=side,
            data_schema=schema,
            errors=errors,
            description_placeholders={"origin": self._origin.name if self._origin else ""},
        )

    def _journey_id(self, origin: journeys.Station, destination: journeys.Station) -> str:
        """Told by the stops of both stations and the companies: the same journey is added once, and the way back is
        another one."""
        companies = sorted(f"{cls.id}:{network.id}" for cls, network in self._companies)
        digest = hashlib.sha256(json.dumps([origin.stops, destination.stops, companies]).encode()).hexdigest()
        return f"journey_{digest[:16]}"

    async def _journey_errors(self, origin: journeys.Station, destination: journeys.Station) -> dict[str, str]:
        """No error when a train takes one from the station to the other within the day ahead."""
        try:
            places = (journeys.Place(origin.name, origin.stops), journeys.Place(destination.name, destination.stops))
            networks, _ = await load_networks(self.hass, self._journey_providers, scope=places)
            found = await self.hass.async_add_executor_job(
                partial(journeys.plan, networks, {}, origin.stops, destination.stops, dt_util.now(), count=1)
            )
        except ProviderError:
            return {"base": "cannot_connect"}
        return {} if found else {"base": "no_journey"}

    def _network_id(self) -> str:
        """Told by the companies alone: the same set of companies is added once, whatever the order they were ticked."""
        companies = sorted(f"{cls.id}:{network.id}" for cls, network in self._companies)
        return f"network_{hashlib.sha256(json.dumps(companies).encode()).hexdigest()[:16]}"

    async def async_step_create_network(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The timetables are downloaded: the entry of the whole network of the companies."""
        data: dict[str, Any] = {
            CONF_KIND: KIND_NETWORK,
            CONF_COMPANIES: [
                {CONF_PROVIDER: cls.id, CONF_NETWORK: network.as_dict()} for cls, network in self._companies
            ],
        }
        if self._api_key:
            data[CONF_API_KEY] = self._api_key
        names = [provider.network_name for provider in self._journey_providers]
        title = f"Network {names[0]}" if len(names) == 1 else " + ".join(names)
        return self.async_create_entry(title=title, data=data)

    def _create_journey(self, origin: journeys.Station, destination: journeys.Station) -> ConfigFlowResult:
        data: dict[str, Any] = {
            CONF_KIND: KIND_JOURNEY,
            CONF_COMPANIES: [
                {CONF_PROVIDER: cls.id, CONF_NETWORK: network.as_dict()} for cls, network in self._companies
            ],
            CONF_ORIGIN: {"name": origin.name, "stops": [list(stop) for stop in origin.stops]},
            CONF_DESTINATION: {"name": destination.name, "stops": [list(stop) for stop in destination.stops]},
        }
        if self._api_key:
            data[CONF_API_KEY] = self._api_key
        return self.async_create_entry(title=f"{origin.name} → {destination.name}", data=data)

    async def async_step_mobility(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Bike-share stations and park-and-rides followed alone, with no stop: one entry per network."""
        provider = self._provider()
        unique_id = f"{provider.key}_{KIND_MOBILITY}"
        if any(entry.unique_id == unique_id for entry in self._async_current_entries(include_ignore=False)):
            return self.async_abort(reason="mobility_configured")
        await self.async_set_unique_id(unique_id)
        if not self._stations:
            try:
                found = await provider.mobility()
            except ProviderAuthError:
                return self._user_form({"base": "invalid_auth"})
            except ProviderError:
                return self.async_abort(reason="cannot_connect")
            if not found:
                return self.async_abort(reason="no_station")
            self._stations = _all_stations(found)
        errors: dict[str, str] = {}
        if user_input is not None:
            picked = [key for key in user_input.get(CONF_MOBILITY) or [] if key in self._stations]
            if not picked:
                errors[CONF_MOBILITY] = "no_station_selected"
            else:
                data: dict[str, Any] = {CONF_PROVIDER: self._provider_id, CONF_KIND: KIND_MOBILITY}
                if self._api_key:
                    data[CONF_API_KEY] = self._api_key
                if self._network:
                    data[CONF_NETWORK] = self._network.as_dict()
                return self.async_create_entry(
                    title=f"{provider.network_name} bikes & P+R",
                    data=data,
                    options={
                        CONF_MOBILITY: picked,
                        CONF_MOBILITY_NAMES: {key: self._stations[key][0] for key in picked},
                    },
                )
        schema = vol.Schema({vol.Required(CONF_MOBILITY, default=[]): _stations_selector(self._stations)})
        return self.async_show_form(
            step_id="mobility",
            data_schema=schema,
            errors=errors,
            description_placeholders={"network": provider.network_name},
        )

    async def async_step_stop(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            stop = self._stops[user_input[CONF_STOP]]
            await self.async_set_unique_id(f"{self._provider().key}_{stop.key}")
            self._abort_if_unique_id_configured()
            try:
                self._lines = await self._provider().lines_at_stop(stop)
            except ProviderError:
                errors["base"] = "cannot_connect"
            else:
                self._stop = stop
                if not self._lines:
                    return self.async_abort(reason="no_line")
                return await self.async_step_lines()
        options = [
            SelectOptionDict(value=key, label=_stop_label(stop, self._hints.get(key)))
            for key, stop in self._stops.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_STOP): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="stop", data_schema=schema, errors=errors)

    async def async_step_lines(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._stop is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = [lid for lid in user_input.get(CONF_LINES, []) if any(line.id == lid for line in self._lines)]
            if not selected:
                errors[CONF_LINES] = "no_line_selected"
            else:
                stop = self._stop
                data: dict[str, Any] = {
                    CONF_PROVIDER: self._provider_id,
                    CONF_STOP_ID: stop.id,
                    CONF_STOP_NAME: stop.name,
                    CONF_STOP_CITY: stop.city,
                    CONF_MODE: stop.mode,
                    CONF_LINE_NAMES: {line.id: line.short_name for line in self._lines},
                }
                if self._api_key:
                    data[CONF_API_KEY] = self._api_key
                if self._network:
                    data[CONF_NETWORK] = self._network.as_dict()
                return self.async_create_entry(
                    title=f"{self._provider().network_name} {stop.name}",
                    data=data,
                    options={CONF_LINES: selected},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_LINES, default=[line.id for line in self._lines]): _lines_selector(self._lines),
            }
        )
        return self.async_show_form(
            step_id="lines",
            data_schema=schema,
            errors=errors,
            description_placeholders={"stop": self._stop.label},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PublicTransportOptionsFlow()


def _interval_and_key(entry: ConfigEntry) -> dict[Any, Any]:
    """The fields of the update interval and of the API key (the one typed at setup, or in the options)."""
    key = entry.options.get(CONF_API_KEY, entry.data.get(CONF_API_KEY))
    return {
        vol.Required(
            CONF_SCAN_INTERVAL, default=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        ): _INTERVAL,
        vol.Optional(CONF_API_KEY, description={"suggested_value": key}): PASSWORD,
    }


def _pause_schema(schema, entry):
    current = entry.options.get(CONF_PAUSE, {})
    fields = {
        "days": SelectSelector(
            SelectSelectorConfig(options=list("1234567"), multiple=True, translation_key="weekdays")
        ),
        "start": TimeSelector(),
        "end": TimeSelector(),
        "first": DateSelector(),
        "last": DateSelector(),
    }
    form = vol.Schema(
        {
            vol.Optional(key, description={"suggested_value": current[key]} if key in current else {}): selector
            for key, selector in fields.items()
        }
    )
    return schema.extend({vol.Optional(CONF_PAUSE): section(form, {"collapsed": True})})


def _pause_options(values, errors):
    pause = {k: v for k, v in (values.get(CONF_PAUSE) or {}).items() if v}
    start, end = pause.get("start"), pause.get("end")
    first, last = pause.get("first"), pause.get("last")
    if (
        bool(start) != bool(end)
        or (start and start[:5] == end[:5])
        or bool(first) != bool(last)
        or (first and last < first)
    ):
        errors["base"] = "invalid_pause"
    return {CONF_PAUSE: pause} if pause else {}


class PublicTransportOptionsFlow(AlertOptionsMixin, OptionsFlow):
    """Lines followed, polling interval, departures kept and the network's API key."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if is_journey_entry(self.config_entry):
            return await self.async_step_journey(user_input)
        if is_mobility_entry(self.config_entry):
            return await self.async_step_stations(user_input)
        if is_network_entry(self.config_entry):
            return await self.async_step_network_entry(user_input)
        entry = self.config_entry
        errors: dict[str, str] = {}
        names: dict[str, str] = dict(entry.data.get(CONF_LINE_NAMES, {}))
        lines = await self._lines(entry, names, list(entry.options.get(CONF_LINES, [])))
        followed = list(entry.options.get(CONF_MOBILITY, []))
        stations = await self._stations(entry, followed)
        # A company that publishes timetable pages only: the option to read the pages of its whole network.
        pages = issubclass(PROVIDERS.get(entry.data.get(CONF_PROVIDER), Provider), StationPagesProvider)
        if user_input is not None:
            pause = _pause_options(user_input, errors)
            if not user_input.get(CONF_LINES):
                errors[CONF_LINES] = "no_line_selected"
            elif not errors:
                options = {
                    **pause,
                    CONF_LINES: list(user_input[CONF_LINES]),
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_MAX_DEPARTURES: int(user_input[CONF_MAX_DEPARTURES]),
                }
                if stations or followed:
                    picked = list(user_input.get(CONF_MOBILITY) or [])
                    known: dict[str, str] = {**entry.options.get(CONF_MOBILITY_NAMES, {})}
                    known.update({key: name for key, (name, _) in stations.items()})
                    options[CONF_MOBILITY] = picked
                    options[CONF_MOBILITY_NAMES] = {key: known.get(key, key.split(":", 1)[-1]) for key in picked}
                if pages:
                    options[CONF_WHOLE_NETWORK] = bool(user_input.get(CONF_WHOLE_NETWORK))
                # An emptied field removes the key (the entry data keeps the one typed at setup otherwise).
                options[CONF_API_KEY] = (user_input.get(CONF_API_KEY) or "").strip()
                # Lines discovered since the entry was made keep their names for the sensors.
                known = {line.id: line.short_name for line in lines}
                if known.keys() - names.keys():
                    self.hass.config_entries.async_update_entry(
                        entry, data={**entry.data, CONF_LINE_NAMES: {**names, **known}}
                    )
                return await self.alert_continue(options, list(user_input[CONF_ALERT_SOURCES]), False)

        current = entry.options
        api_key = current.get(CONF_API_KEY, entry.data.get(CONF_API_KEY))
        schema = vol.Schema(
            {
                vol.Required(CONF_LINES, default=list(current.get(CONF_LINES, []))): _lines_selector(lines),
                vol.Required(
                    CONF_SCAN_INTERVAL, default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): _INTERVAL,
                vol.Required(
                    CONF_MAX_DEPARTURES, default=current.get(CONF_MAX_DEPARTURES, DEFAULT_MAX_DEPARTURES)
                ): NumberSelector(NumberSelectorConfig(min=1, max=20, step=1, mode=NumberSelectorMode.BOX)),
                vol.Optional(CONF_API_KEY, description={"suggested_value": api_key}): PASSWORD,
            }
        )
        if stations:
            schema = schema.extend({vol.Optional(CONF_MOBILITY, default=followed): _stations_selector(stations)})
        if pages:
            whole = bool(current.get(CONF_WHOLE_NETWORK))
            schema = schema.extend({vol.Optional(CONF_WHOLE_NETWORK, default=whole): BooleanSelector()})
        schema = schema.extend(self.alert_field())
        return self.async_show_form(step_id="init", data_schema=_pause_schema(schema, entry), errors=errors)

    async def async_step_journey(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A journey: the update interval, the journeys kept and the key of the companies' API."""
        entry = self.config_entry
        errors: dict[str, str] = {}
        if user_input is not None:
            pause = _pause_options(user_input, errors)
            if not errors:
                options = {
                    **pause,
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_MAX_DEPARTURES: int(user_input[CONF_MAX_DEPARTURES]),
                    # An emptied field removes the key, as for a stop.
                    CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
                }
                return await self.alert_continue(options, list(user_input[CONF_ALERT_SOURCES]), True)
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): _INTERVAL,
                vol.Required(
                    CONF_MAX_DEPARTURES, default=entry.options.get(CONF_MAX_DEPARTURES, DEFAULT_MAX_JOURNEYS)
                ): NumberSelector(NumberSelectorConfig(min=1, max=MAX_JOURNEYS, step=1, mode=NumberSelectorMode.BOX)),
                vol.Optional(
                    CONF_API_KEY,
                    description={"suggested_value": entry.options.get(CONF_API_KEY, entry.data.get(CONF_API_KEY))},
                ): PASSWORD,
            }
        )
        schema = schema.extend(self.alert_field())
        return self.async_show_form(step_id="journey", data_schema=_pause_schema(schema, entry), errors=errors)

    async def async_step_network_entry(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A whole network: the update interval, whether the companies read page by page read their whole network (on
        by default), the pause and the key of the companies' API. No line to choose, and no alert source."""
        entry = self.config_entry
        errors: dict[str, str] = {}
        pages = any(
            issubclass(PROVIDERS.get(company[CONF_PROVIDER], Provider), StationPagesProvider)
            for company in entry.data[CONF_COMPANIES]
        )
        if user_input is not None:
            pause = _pause_options(user_input, errors)
            if not errors:
                options = {
                    **pause,
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    # An emptied field removes the key, as for a stop.
                    CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
                }
                if pages:
                    options[CONF_WHOLE_NETWORK] = bool(user_input.get(CONF_WHOLE_NETWORK))
                return self.async_create_entry(data=options)
        schema = vol.Schema(_interval_and_key(entry))
        if pages:
            whole = bool(entry.options.get(CONF_WHOLE_NETWORK, True))
            schema = schema.extend({vol.Optional(CONF_WHOLE_NETWORK, default=whole): BooleanSelector()})
        return self.async_show_form(step_id="network_entry", data_schema=_pause_schema(schema, entry), errors=errors)

    async def async_step_stations(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """An entry of stations alone: the stations followed and the update interval."""
        entry = self.config_entry
        errors: dict[str, str] = {}
        followed = list(entry.options.get(CONF_MOBILITY, []))
        names: dict[str, str] = dict(entry.options.get(CONF_MOBILITY_NAMES, {}))
        coordinator = getattr(entry, "runtime_data", None)
        found: list[Mobility] = []
        if coordinator is not None:
            try:
                found = list(coordinator.mobility.values()) or await coordinator.provider.mobility()
            except ProviderError:
                found = []
        stations = _all_stations(found, followed, names)
        if user_input is not None:
            pause = _pause_options(user_input, errors)
            picked = [key for key in user_input.get(CONF_MOBILITY) or [] if key in stations]
            if not picked:
                errors[CONF_MOBILITY] = "no_station_selected"
            elif not errors:
                return self.async_create_entry(
                    data={
                        **pause,
                        CONF_MOBILITY: picked,
                        CONF_MOBILITY_NAMES: {key: stations[key][0] for key in picked},
                        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                        # An emptied field removes the key, as for a stop.
                        CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
                    }
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_MOBILITY, default=followed): _stations_selector(stations),
                vol.Required(
                    CONF_SCAN_INTERVAL, default=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): _INTERVAL,
                vol.Optional(
                    CONF_API_KEY,
                    description={"suggested_value": entry.options.get(CONF_API_KEY, entry.data.get(CONF_API_KEY))},
                ): PASSWORD,
            }
        )
        return self.async_show_form(step_id="stations", data_schema=_pause_schema(schema, entry), errors=errors)

    async def _stations(self, entry: ConfigEntry, followed: list[str]) -> dict[str, tuple[str, str]]:
        """Bike-share stations and park-and-rides to follow with the stop: (name, label) by key, nearest first within
        `MOBILITY_RADIUS` (all of them, by name, when the stop's place is unknown), plus the followed ones."""
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator is None or not coordinator.provider.has_mobility:
            return {}
        provider = coordinator.provider
        try:
            found = list(coordinator.mobility.values()) or await provider.mobility()
            place = await provider.stop_location(entry_stop(entry))
        except ProviderError:
            return {}
        return _station_choices(found, place, followed)

    async def _lines(self, entry: ConfigEntry, names: dict[str, str], selected: list[str]) -> list[Line]:
        """Lines serving the stop now (and the followed ones it no longer lists); the known ones offline."""
        known = [Line(id=lid, short_name=name) for lid, name in names.items()]
        coordinator = getattr(entry, "runtime_data", None)
        if coordinator is None:
            return known
        try:
            found = await coordinator.provider.lines_at_stop(entry_stop(entry), coordinator.lines)
        except ProviderError:
            return known
        ids = {line.id for line in found}
        return found + [line for line in known if line.id not in ids and line.id in selected]


def _operator_label(cls: type[Provider], network: GtfsNetwork) -> str:
    return f"{network.name} — {network.area}" + (" (API key)" if cls.network_needs_key(network) else "")


def _journey_station_label(station: journeys.Station, names: dict[str, str]) -> str:
    """The name, the companies and the lines serving a station, to tell stations of the same name apart."""
    lines = ", ".join(station.lines[:MAX_STATION_LINES]) + ("…" if len(station.lines) > MAX_STATION_LINES else "")
    parts = [station.name, ", ".join(names.get(key, key) for key in station.networks), lines]
    return " · ".join(part for part in parts if part)


async def _hints(provider: Provider, stops: list[Stop]) -> dict[str, tuple[list[str], list[str]]]:
    """Lines serving each stop found and the destinations of its coming passages, when the network tells:
    they tell apart stops of the same name (both sides of a street, the platforms of a metro station)."""
    found: dict[str, tuple[list[str], list[str]]] = {}
    for index, fetch in enumerate((getattr(provider, "served_lines", None), getattr(provider, "destinations", None))):
        if fetch is None:
            continue
        try:
            values = await fetch(stops)
        except ProviderError:
            continue
        for key, names in values.items():
            found.setdefault(key, ([], []))[index].extend(names)
    return found


# Destinations listed in a stop label, at most: enough to tell the directions apart.
MAX_DESTINATIONS = 3


def _stop_label(stop: Stop, hints: tuple[list[str], list[str]] | None) -> str:
    lines, destinations = hints or ([], [])
    parts = [stop.label, stop.mode.capitalize()]
    if lines:
        parts.append(", ".join(lines))
    if destinations:
        more = "…" if len(destinations) > MAX_DESTINATIONS else ""
        parts.append("→ " + " / ".join(destinations[:MAX_DESTINATIONS]) + more)
    return " · ".join(parts)


def _station_choices(
    stations: list[Mobility], place: tuple[float, float] | None, followed: list[str]
) -> dict[str, tuple[str, str]]:
    """(name, label) by key: nearest first within `MOBILITY_RADIUS` of `place` (by name without a place), at most
    `MAX_MOBILITY_CHOICES`, plus every followed station whatever its distance."""

    def metres(station: Mobility) -> float | None:
        if place is None or station.latitude is None or station.longitude is None:
            return None
        return geo_distance(place[0], place[1], float(station.latitude), float(station.longitude))

    ranked = sorted(((metres(s), s) for s in stations), key=lambda x: (x[0] is None, x[0] or 0, x[1].name.lower()))
    choices: dict[str, tuple[str, str]] = {}
    for dist, station in ranked:
        # With the stop's place, a bike station with no place of its own is offered only once followed. The car parks of
        # a network that does not place them (TCL) are few: all offered, after the others.
        unplaced_park = dist is None and station.kind == "park"
        near = place is None or (dist is not None and dist <= MOBILITY_RADIUS)
        if station.key not in followed and not unplaced_park and (not near or len(choices) >= MAX_MOBILITY_CHOICES):
            continue
        name = _station_label(station.kind, station.name)
        where = (
            "" if dist is None else (f" · {dist / 1000:.1f} km" if dist >= 1000 else f" · {round(dist / 10) * 10} m")
        )
        choices[station.key] = (station.name, name + where)
    return choices
