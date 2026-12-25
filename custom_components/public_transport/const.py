"""Constants for the Public Transport integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "public_transport"

CONF_PROVIDER: Final = "provider"
CONF_STOP_ID: Final = "stop_id"
CONF_STOP_NAME: Final = "stop_name"
CONF_STOP_CITY: Final = "stop_city"
CONF_MODE: Final = "mode"
CONF_NETWORK: Final = "network"
CONF_LINES: Final = "lines"
CONF_QUERY: Final = "query"
CONF_STOP: Final = "stop"
CONF_PAUSE: Final = "pause"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_MAX_DEPARTURES: Final = "max_departures"
# An entry of a station of a company that publishes timetable pages: read every page of the company's network, in the
# background (providers.station_pages), not only the pages of the stations and journeys followed.
CONF_WHOLE_NETWORK: Final = "whole_network"
# Bike-share stations and park-and-rides followed with the stop (keys "bike:<id>" / "park:<id>"), on networks that
# publish them (Provider.has_mobility).
CONF_MOBILITY: Final = "mobility"
# An entry of bike-share stations and park-and-rides alone, with no stop (data `kind`): one per network.
CONF_KIND: Final = "kind"
KIND_MOBILITY: Final = "mobility"
# An entry of a journey from a station to another, over the networks of the companies chosen (data `kind`): the
# companies (provider id and network of each), and the stations (name and stops: network key and stop id).
KIND_JOURNEY: Final = "journey"
CONF_COMPANIES: Final = "companies"
# An entry of a whole network (data `kind`): every line and station of one company or several (the same `companies`),
# for the map of the network, with no stop of its own.
KIND_NETWORK: Final = "network"
CONF_ORIGIN: Final = "origin"
CONF_DESTINATION: Final = "destination"
# Their names when they were chosen (sensor names, offline).
CONF_MOBILITY_NAMES: Final = "mobility_names"
# The options list the stations within this distance of the stop (metres), nearest first, and the followed ones.
MOBILITY_RADIUS: Final = 3000
MAX_MOBILITY_CHOICES: Final = 20

# Real-time data changes about every 30 s: one minute is close enough for a countdown that the card ticks itself,
# and the network coordinator asks for every stop of a network in one request.
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 600
DEFAULT_MAX_DEPARTURES: Final = 6
# Journeys kept in the attributes of a journey entry (the option reuses CONF_MAX_DEPARTURES).
DEFAULT_MAX_JOURNEYS: Final = 5
MAX_JOURNEYS: Final = 10
# Traffic alerts and line colors change rarely: fetched less often than the departures.
# Some networks (e.g. SNCF) broadcast every regional disruption network-wide, with no line in the feed, so a
# single stop would otherwise inherit hundreds of them. Line-scoped alerts are always kept; the network-wide
# ones are capped per stop.
MAX_NETWORK_ALERTS_PER_STOP: Final = 3

ALERTS_REFRESH: Final = timedelta(minutes=5)
LINES_REFRESH: Final = timedelta(hours=24)
# A departure stays listed this long after its time (the vehicle may still be at the stop).
DEPARTED_GRACE: Final = timedelta(seconds=30)

# Where an entry's alerts come from (option `alert_sources`: the list of sources ticked; absent in an older entry:
# the network's own, as before; an empty list: none).
CONF_ALERT_SOURCES: Final = "alert_sources"
SOURCE_NETWORK: Final = "network"
SOURCE_EKISPERT: Final = "ekispert"
SOURCE_NAVITIME: Final = "navitime"
SOURCE_PHONE: Final = "phone"
ALERT_SOURCES: Final = (SOURCE_NETWORK, SOURCE_EKISPERT, SOURCE_NAVITIME, SOURCE_PHONE)
DEFAULT_ALERT_SOURCES: Final = (SOURCE_NETWORK,)
# The names an alert carries (`source` of the alert) for the sources that are not the network's own.
SOURCE_NAMES: Final = {
    SOURCE_EKISPERT: "Ekispert",
    SOURCE_NAVITIME: "NAVITIME",
    SOURCE_PHONE: "Phone notification",
}
CONF_EKISPERT_KEY: Final = "ekispert_key"
CONF_EKISPERT_LINES: Final = "ekispert_lines"
CONF_NAVITIME_HOST: Final = "navitime_host"
CONF_NAVITIME_CID: Final = "navitime_cid"
CONF_NAVITIME_LINKS: Final = "navitime_links"
CONF_PHONE_ENTITY: Final = "phone_entity"
CONF_PHONE_APPS: Final = "phone_apps"
CONF_PHONE_WORDS: Final = "phone_words"
CONF_PHONE_DURATION: Final = "phone_duration"
CONF_ALERT_INTERVAL: Final = "alert_interval"
CONF_WATCH: Final = "watch"
# Every secret an entry may hold, hidden from the diagnostics.
SECRET_KEYS: Final = frozenset({CONF_EKISPERT_KEY, CONF_NAVITIME_CID})
# Minutes between two requests of a source that needs a key: every call counts in a quota, or is paid.
DEFAULT_ALERT_INTERVAL: Final = 30
MIN_ALERT_INTERVAL: Final = 5
MAX_ALERT_INTERVAL: Final = 240
DEFAULT_PHONE_DURATION: Final = 120

SERVICE_REFRESH: Final = "refresh"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"

FRONTEND_URL: Final = "/public_transport_static"
CARD_FILENAME: Final = "public-transport-card.js"
# Network logos served with the card: frontend/logos/<provider key>.svg or .png (":" of generic networks as "-").
LOGOS_DIR: Final = "logos"
