"""Transit network providers: one class per network (or per generic feed format), registered here."""

from __future__ import annotations

from typing import Any

import aiohttp

from .base import (
    Alert,
    Departure,
    Line,
    Mobility,
    Provider,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    Stop,
)
from .cts import CtsProvider
from .gtfs import GtfsNetwork, GtfsProvider, fetch_catalog, search_networks
from .gtfs_jp import GtfsJpProvider
from .idfm import IdfmProvider
from .jreast import JrEastProvider
from .kobe_subway import KobeSubwayProvider
from .odpt import OdptProvider
from .open_subway import OpenSubwayProvider
from .osaka_metro import OsakaMetroProvider
from .seibu import SeibuProvider
from .star import StarProvider
from .tcl import TclProvider
from .world import WorldGtfsProvider

PROVIDERS: dict[str, type[Provider]] = {
    cls.id: cls
    for cls in (
        StarProvider,
        IdfmProvider,
        TclProvider,
        CtsProvider,
        GtfsProvider,
        WorldGtfsProvider,
        OdptProvider,
        GtfsJpProvider,
        SeibuProvider,
        OpenSubwayProvider,
        JrEastProvider,
        OsakaMetroProvider,
        KobeSubwayProvider,
    )
}


def journey_networks() -> list[tuple[type[Provider], GtfsNetwork]]:
    """Every network a journey can be made over, with its provider: those of the providers that allow journeys."""
    return [(cls, network) for cls in PROVIDERS.values() if cls.journeys for network in cls.networks]


def create_provider(
    provider_id: str, session: aiohttp.ClientSession, api_key: str | None = None, **kwargs: Any
) -> Provider:
    """An instance of the provider registered under this id (kwargs: network, cache_dir, executor, language)."""
    try:
        cls = PROVIDERS[provider_id]
    except KeyError as err:
        raise ProviderError(f"Unknown network: {provider_id}") from err
    return cls(session, api_key, **kwargs)


__all__ = [
    "PROVIDERS",
    "Alert",
    "Departure",
    "GtfsNetwork",
    "GtfsProvider",
    "Line",
    "Mobility",
    "Provider",
    "ProviderAuthError",
    "ProviderError",
    "ProviderRateLimitError",
    "Stop",
    "create_provider",
    "fetch_catalog",
    "journey_networks",
    "search_networks",
]
