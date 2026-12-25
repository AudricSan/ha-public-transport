"""The world GTFS provider: the Mobility Database catalogue, its search and setup, and the real-time key."""

from __future__ import annotations

import csv
import io

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.providers import (
    PROVIDERS,
    GtfsNetwork,
    GtfsProvider,
    ProviderAuthError,
    ProviderError,
    create_provider,
    fetch_catalog,
    search_networks,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.countries import COUNTRIES, country_keywords, country_name
from custom_components.public_transport.providers.world import (
    CATALOG_URL,
    WorldGtfsProvider,
    fetch_world_catalog,
    networks_from_csv,
)

from . import gtfs_data as data
from .test_gtfs import mock_feeds

COLUMNS = [
    "id",
    "data_type",
    "entity_type",
    "location.country_code",
    "location.subdivision_name",
    "location.municipality",
    "provider",
    "name",
    "status",
    "urls.direct_download",
    "urls.authentication_type",
    "urls.api_key_parameter_name",
    "static_reference",
]
KEY = "s3cret key&1"
SNCB_RT = "https://api.example.be/rt/trip-update"
SNCB_ALERTS = "https://api.example.be/rt/alert"


def feed_row(**values: str) -> dict[str, str]:
    row = dict.fromkeys(COLUMNS, "")
    row.update({"status": "active", "urls.authentication_type": "0", **values})
    return row


def to_csv(rows: list[dict[str, str]], *, bom: bool = False) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return ("﻿" if bom else "") + out.getvalue()


def static(ident: str, url: str, **values: str) -> dict[str, str]:
    return feed_row(id=ident, data_type="gtfs", **{"urls.direct_download": url}, **values)


def realtime(ident: str, url: str, kind: str, reference: str, **values: str) -> dict[str, str]:
    return feed_row(
        id=ident,
        data_type="gtfs_rt",
        entity_type=kind,
        static_reference=reference,
        **{"urls.direct_download": url},
        **values,
    )


def sample_rows() -> list[dict[str, str]]:
    sncb = {
        "provider": "Société nationale des chemins de fer belges (NMBS-SNCB)",
        "location.country_code": "BE",
        "location.subdivision_name": "Brussels-Capital",
        "location.municipality": "City of Brussels",
    }
    keyed = {"urls.authentication_type": "2", "urls.api_key_parameter_name": "bmc-partner-key"}
    return [
        static("mdb-3677", "https://example.be/static.zip", name="Belgian Mobility Company", **sncb),
        realtime("mdb-3681", SNCB_RT, "tu", "mdb-3677", **sncb, **keyed),
        realtime("mdb-3680", SNCB_ALERTS, "sa", "mdb-3677", **sncb, **keyed),
        realtime("mdb-9999", "https://example.be/positions.pb", "vp", "mdb-3677", **sncb),
        # A timetable with no real time at all.
        static("mdb-1859", "https://example.be/improved.zip", name="unofficial feed", **sncb),
        # A network with an open real-time feed, shared with a second timetable.
        static("mdb-10", "https://example.fr/a.zip", provider="Alpha", **{"location.country_code": "FR"}),
        static("mdb-11", "https://example.fr/b.zip", provider="Bravo", **{"location.country_code": "FR"}),
        realtime("mdb-12", "https://example.fr/rt.pb", "tu|sa|vp", "mdb-10|mdb-11|mdb-404", provider="Alpha"),
        # What is left out.
        static("mdb-20", "https://example.org/old.zip", provider="Old", status="deprecated"),
        static("mdb-21", "https://example.org/off.zip", provider="Off", status="inactive"),
        static("mdb-22", "https://example.org/key.zip", provider="Keyed", **{"urls.authentication_type": "1"}),
        static("mdb-23", "", provider="Nowhere"),
        static("mdb-24", "https://example.fr/a.zip", provider="Same file as Alpha"),
        feed_row(id="gbfs-1", data_type="gbfs", **{"urls.direct_download": "https://example.org/gbfs.json"}),
    ]


def by_id(networks: list[GtfsNetwork]) -> dict[str, GtfsNetwork]:
    return {n.id: n for n in networks}


# ── The catalogue ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_catalogue_keeps_the_timetables_with_no_key() -> None:
    networks = by_id(networks_from_csv(to_csv(sample_rows())))
    assert set(networks) == {"mdb-3677", "mdb-1859", "mdb-10", "mdb-11"}


def test_catalogue_real_time_by_static_reference() -> None:
    networks = by_id(networks_from_csv(to_csv(sample_rows())))
    sncb = networks["mdb-3677"]
    assert sncb.gtfs_url == "https://example.be/static.zip"
    assert sncb.realtime_urls == (SNCB_RT,)  # trip updates; positions (vp) are ignored
    assert sncb.alerts_urls == (SNCB_ALERTS,)
    assert (sncb.key_name, sncb.key_in, sncb.key_urls) == ("bmc-partner-key", "header", (SNCB_RT, SNCB_ALERTS))
    assert sncb.bikes_urls == ()
    assert sncb.name == "Société nationale des chemins de fer belges (NMBS-SNCB) (Belgian Mobility Company)"
    assert sncb.area == "City of Brussels, Brussels-Capital, Belgium"
    # The names of the country are searched, not saved.
    assert "belgique" in sncb.keywords.casefold()
    assert "keywords" not in sncb.as_dict()
    assert GtfsNetwork.from_dict(sncb.as_dict()) == sncb
    # A timetable with no real time is kept as it is.
    alone = networks["mdb-1859"]
    assert (alone.realtime_urls, alone.alerts_urls, alone.key_name, alone.key_urls) == ((), (), "", ())
    # One real-time feed for several timetables (an unknown one is ignored), open, in both lists.
    for ident in ("mdb-10", "mdb-11"):
        assert networks[ident].realtime_urls == ("https://example.fr/rt.pb",)
        assert networks[ident].alerts_urls == ("https://example.fr/rt.pb",)
        assert networks[ident].key_urls == ()


def test_catalogue_key_in_the_query_and_mixed_ways() -> None:
    rows = [
        static("mdb-1", "https://a.example/s.zip", provider="A"),
        realtime(
            "mdb-2",
            "https://a.example/tu",
            "tu",
            "mdb-1",
            **{"urls.authentication_type": "1"},
            **{"urls.api_key_parameter_name": "k"},
        ),
        # Another way to send the key: left out, there is one key a network.
        realtime(
            "mdb-3",
            "https://a.example/sa",
            "sa",
            "mdb-1",
            **{"urls.authentication_type": "2"},
            **{"urls.api_key_parameter_name": "X-Key"},
        ),
        # A key with no name to send it under cannot be used.
        realtime("mdb-4", "https://a.example/tu2", "tu", "mdb-1", **{"urls.authentication_type": "2"}),
        # An open feed stays open next to a keyed one.
        realtime("mdb-5", "https://a.example/tu3", "tu", "mdb-1"),
    ]
    (network,) = networks_from_csv(to_csv(rows))
    assert network.realtime_urls == ("https://a.example/tu", "https://a.example/tu3")
    assert network.alerts_urls == ()
    assert (network.key_name, network.key_in, network.key_urls) == ("k", "query", ("https://a.example/tu",))


def test_catalogue_status_bom_and_names() -> None:
    rows = [
        static("mdb-1", "https://a.example/1.zip", provider="First", status=""),
        static("mdb-2", "https://a.example/2.zip", provider="", name="Only a name"),
        static("mdb-3", "https://a.example/3.zip", provider="P" * 300),
        static("mdb-4", "https://a.example/4.zip", provider="Future", status="future"),
    ]
    networks = by_id(networks_from_csv(to_csv(rows, bom=True)))
    assert set(networks) == {"mdb-1", "mdb-2", "mdb-3"}
    assert networks["mdb-2"].name == "Only a name"
    assert networks["mdb-1"].area == ""
    assert networks["mdb-1"].keywords == ""
    assert networks["mdb-3"].name.endswith("…") and len(networks["mdb-3"].name) <= 90


def test_country_names() -> None:
    assert country_name("JP") == "Japan" and country_name("jp") == "Japan"
    # A code the table does not know yet is shown as it is.
    assert country_name("QQ") == "QQ" and country_keywords("QQ") == "QQ"
    assert all(len(code) == 2 and code.isupper() and names for code, names in COUNTRIES.items())
    # Every code of the catalogue has a name (the country of a network is never shown as a bare code).
    assert {"BE", "DE", "FR", "GB", "JP", "US", "XK"} <= set(COUNTRIES)


def test_catalogue_without_rows_or_columns() -> None:
    assert networks_from_csv("") == []
    assert networks_from_csv(to_csv([])) == []
    assert networks_from_csv("a,b\n1,2\n") == []


def test_search_by_country_code_name_and_id() -> None:
    networks = networks_from_csv(to_csv(sample_rows()))
    assert {n.id for n in search_networks(networks, "BE")} >= {"mdb-3677", "mdb-1859"}
    # The country by its English, French or local name, case and accents ignored.
    for country in ("Belgium", "belgique", "België", "BELGIEN"):
        assert {n.id for n in search_networks(networks, country)} == {"mdb-3677", "mdb-1859"}, country
    assert {n.id for n in search_networks(networks, "france")} == {"mdb-10", "mdb-11"}
    assert [n.id for n in search_networks(networks, "unofficial belgique")] == ["mdb-1859"]
    assert search_networks(networks, "Allemagne") == []
    assert {n.id for n in search_networks(networks, "sncb")} == {"mdb-3677", "mdb-1859"}
    assert [n.id for n in search_networks(networks, "unofficial brussels")] == ["mdb-1859"]
    assert [n.id for n in search_networks(networks, "mdb-3677")] == ["mdb-3677"]
    assert search_networks(networks, "tokyo") == []


async def test_fetch_world_catalogue(hass, aioclient_mock) -> None:
    aioclient_mock.get(CATALOG_URL, content=to_csv(sample_rows(), bom=True).encode("utf-8"))
    session = async_get_clientsession(hass)
    # Through the executor, and inline.
    for executor in (hass.async_add_executor_job, None):
        assert {n.id for n in await fetch_world_catalog(session, executor)} == {
            "mdb-3677",
            "mdb-1859",
            "mdb-10",
            "mdb-11",
        }
    # The hook of the provider.
    assert len(await WorldGtfsProvider.catalog(session, hass.async_add_executor_job)) == 4
    aioclient_mock.clear_requests()
    aioclient_mock.get(CATALOG_URL, status=500)
    with pytest.raises(ProviderError):
        await fetch_world_catalog(session)
    aioclient_mock.clear_requests()
    aioclient_mock.get(CATALOG_URL, exc=TimeoutError)
    with pytest.raises(ProviderError):
        await fetch_world_catalog(session)


async def test_french_catalogue_hook_is_unchanged(hass, aioclient_mock) -> None:
    aioclient_mock.get(gtfs_module.CATALOG_URL, json=data.catalog())
    session = async_get_clientsession(hass)
    via_hook = await GtfsProvider.catalog(session, hass.async_add_executor_job)
    assert via_hook == await fetch_catalog(session)
    assert [n.id for n in via_hook] == ["reseau-test"]


def test_provider_is_registered() -> None:
    assert PROVIDERS["world_gtfs"] is WorldGtfsProvider
    assert WorldGtfsProvider.needs_network
    assert WorldGtfsProvider.api_key_mode == "optional"
    assert WorldGtfsProvider.refuses_key
    assert WorldGtfsProvider.cache_prefix and WorldGtfsProvider.cache_prefix != GtfsProvider.cache_prefix
    assert not WorldGtfsProvider.journeys and not WorldGtfsProvider.has_mobility


# ── The network as it is kept ─────────────────────────────────────────────────────────────────────────────────────
def test_network_round_trip() -> None:
    sncb = by_id(networks_from_csv(to_csv(sample_rows())))["mdb-3677"]
    again = GtfsNetwork.from_dict(sncb.as_dict())
    assert again == sncb
    assert sncb.as_dict()["key_urls"] == [SNCB_RT, SNCB_ALERTS]


def test_a_network_without_a_key_keeps_its_dict() -> None:
    plain = GtfsNetwork.from_dict(data.NETWORK)
    assert (plain.key_name, plain.key_in, plain.key_urls) == ("", "", ())
    # Nothing is added to what an entry stores when there is no key.
    assert not {"key_name", "key_in", "key_urls"} & set(plain.as_dict())
    assert GtfsNetwork.from_dict(plain.as_dict()) == plain
    # An entry of a former version reads back as before.
    old = {"id": "x", "name": "X", "gtfs_url": "https://x.example/g.zip", "realtime_urls": ["https://x.example/rt"]}
    assert GtfsNetwork.from_dict(old).as_dict() == {
        "id": "x",
        "name": "X",
        "area": "",
        "gtfs_url": "https://x.example/g.zip",
        "realtime_urls": ["https://x.example/rt"],
        "alerts_urls": [],
    }


# ── The key ───────────────────────────────────────────────────────────────────────────────────────────────────────
def world_network(key_in: str = "header") -> dict:
    return {
        **data.NETWORK,
        "id": "mdb-1",
        "key_name": "bmc-partner-key",
        "key_in": key_in,
        "key_urls": [data.RT_URL],
    }


def world(hass, tmp_path, *, key: str | None = KEY, key_in: str = "header") -> WorldGtfsProvider:
    return create_provider(
        "world_gtfs",
        async_get_clientsession(hass),
        key,
        network=world_network(key_in),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )


async def test_the_key_goes_with_the_real_time_only(hass, tmp_path) -> None:
    header = world(hass, tmp_path)
    assert header._auth(data.RT_URL, download=False) == ({"bmc-partner-key": KEY}, {})
    # Never with the timetable, nor to a feed the catalogue did not say needed it.
    assert header._auth(data.GTFS_URL, download=True) == ({}, {})
    assert header._auth(data.RT_URL, download=True) == ({}, {})
    assert header._auth(data.ALERTS_URL, download=False) == ({}, {})
    query = world(hass, tmp_path, key_in="query")
    assert query._auth(data.RT_URL, download=False) == ({}, {"bmc-partner-key": KEY})
    assert query._auth(data.GTFS_URL, download=True) == ({}, {})
    assert world(hass, tmp_path, key=None)._auth(data.RT_URL, download=False) == ({}, {})
    # The plain provider keeps its Bearer header.
    plain = create_provider("gtfs", None, "k", network=data.NETWORK)
    assert plain._auth(data.RT_URL, download=False) == ({"Authorization": "Bearer k"}, {})


async def test_without_a_key_the_keyed_feeds_are_not_tried(hass, aioclient_mock, tmp_path) -> None:
    mock_feeds(aioclient_mock)
    provider = world(hass, tmp_path, key=None)
    assert provider.feed.realtime_urls == () and provider.feed.alerts_urls == (data.ALERTS_URL,)
    assert provider.recent_trip_updates() is None
    assert await provider.trip_updates() == {}
    assert data.RT_URL not in [str(call[1]) for call in aioclient_mock.mock_calls]
    # With the key they are.
    keyed = world(hass, tmp_path)
    assert keyed.feed.realtime_urls == (data.RT_URL,)
    assert await keyed.trip_updates()
    call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == data.RT_URL)
    assert call[3]["bmc-partner-key"] == KEY
    # The timetable download carried no key.
    await keyed.prepare()
    download = next(c for c in aioclient_mock.mock_calls if str(c[1]) == data.GTFS_URL)
    assert "bmc-partner-key" not in (download[3] or {})


async def test_the_key_in_the_query(hass, aioclient_mock, tmp_path) -> None:
    mock_feeds(aioclient_mock)
    provider = world(hass, tmp_path, key_in="query")
    await provider.trip_updates()
    call = next(c for c in aioclient_mock.mock_calls if str(c[1]).startswith(data.RT_URL))
    assert call[1].query["bmc-partner-key"] == KEY
    # The failure of the client holds the URL, so the key: it is hidden, and not kept as the cause.
    failure = aiohttp.ClientError(f"cannot reach {data.RT_URL}?bmc-partner-key=s3cret%20key%261")
    aioclient_mock.clear_requests()
    aioclient_mock.get(data.RT_URL, exc=failure)
    with pytest.raises(ProviderError) as caught:
        await provider._feed(data.RT_URL)
    assert "s3cret" not in str(caught.value) and "***" in str(caught.value)
    assert caught.value.__cause__ is None
    assert "s3cret" not in provider.redact(f"{data.RT_URL}?bmc-partner-key=s3cret+key%261")


async def test_a_key_refused_is_told(hass, aioclient_mock, tmp_path) -> None:
    aioclient_mock.get(data.RT_URL, status=403)
    with pytest.raises(ProviderAuthError):
        await world(hass, tmp_path)._feed(data.RT_URL)
    # A refusal of a timetable (no key sent) is no fault of the key.
    aioclient_mock.get(data.GTFS_URL, status=403)
    with pytest.raises(ProviderError) as caught:
        await world(hass, tmp_path).prepare()
    assert not isinstance(caught.value, ProviderAuthError)


async def test_a_key_refused_by_the_alerts_reaches_the_caller(hass, aioclient_mock, tmp_path) -> None:
    """The alerts are asked for apart from the departures (which fall back on the timetable), so the refusal shows."""
    aioclient_mock.get(data.GTFS_URL, content=data.gtfs_zip(), headers={"ETag": '"v1"'})
    aioclient_mock.get(data.ALERTS_URL, status=401)
    network = {**world_network(), "key_urls": [data.ALERTS_URL]}
    provider = create_provider(
        "world_gtfs",
        async_get_clientsession(hass),
        KEY,
        network=network,
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )
    with pytest.raises(ProviderAuthError):
        await provider.alerts()


async def test_departures_from_the_timetable_alone(hass, aioclient_mock, tmp_path) -> None:
    mock_feeds(aioclient_mock)
    provider = create_provider(
        "world_gtfs",
        async_get_clientsession(hass),
        network={k: v for k, v in data.NETWORK.items() if k not in ("realtime_urls", "alerts_urls")},
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )
    stop = next(iter(await provider.search_stops("gare")))
    found = await provider.departures([stop])
    assert found[stop.key]
    assert not any(d.realtime for d in found[stop.key])
    # Its files are not the French provider's.
    assert (tmp_path / "world-reseau-test.zip").exists()


# ── The config flow ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def clear_cache(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    gtfs_module._STATIC.clear()
    yield
    gtfs_module._STATIC.clear()


async def _start(hass, provider: str):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"provider": provider})


async def test_flow_searches_the_world_catalogue(hass, aioclient_mock) -> None:
    aioclient_mock.get(CATALOG_URL, content=to_csv(sample_rows()).encode("utf-8"))
    result = await _start(hass, "world_gtfs")
    assert result["step_id"] == "world_search"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "tokyo"})
    assert result["errors"] == {"query": "no_network_found"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "sncb"})
    assert result["step_id"] == "network"
    options = result["data_schema"].schema["network"].config["options"]
    assert [o["value"] for o in options] == ["mdb-3677", "mdb-1859"]
    # The catalogue was read once for both searches.
    assert len([c for c in aioclient_mock.mock_calls if str(c[1]) == CATALOG_URL]) == 1


async def test_flow_world_catalogue_unreachable(hass, aioclient_mock) -> None:
    aioclient_mock.get(CATALOG_URL, status=502)
    result = await _start(hass, "world_gtfs")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "x"})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_flow_french_catalogue_keeps_its_step(hass, aioclient_mock) -> None:
    aioclient_mock.get(gtfs_module.CATALOG_URL, json=data.catalog())
    result = await _start(hass, "gtfs")
    assert result["step_id"] == "network_search"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "testville"})
    assert [o["value"] for o in result["data_schema"].schema["network"].config["options"]] == ["reseau-test"]
