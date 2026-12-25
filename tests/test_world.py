"""The world GTFS provider: the Mobility Database catalogue, its search and setup, and the real-time key."""

from __future__ import annotations

import csv
import hashlib
import io
import json

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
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
from custom_components.public_transport.providers.gtfs_rt import DecodeError, _number, parse_feed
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


async def test_without_a_key_the_keyed_feeds_are_tried(hass, aioclient_mock, tmp_path) -> None:
    """SNCB's feeds answer without the key the catalogue asks for: they are read, with no key sent."""
    mock_feeds(aioclient_mock)
    provider = world(hass, tmp_path, key=None)
    assert provider.feed.realtime_urls == (data.RT_URL,)
    assert await provider.trip_updates()
    call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == data.RT_URL)
    assert "bmc-partner-key" not in (call[3] or {})
    # With the key they carry it.
    aioclient_mock.clear_requests()
    mock_feeds(aioclient_mock)
    keyed = world(hass, tmp_path)
    assert keyed.feed.realtime_urls == (data.RT_URL,)
    assert await keyed.trip_updates()
    call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == data.RT_URL)
    assert call[3]["bmc-partner-key"] == KEY
    # The timetable download carried no key.
    await keyed.prepare()
    download = next(c for c in aioclient_mock.mock_calls if str(c[1]) == data.GTFS_URL)
    assert "bmc-partner-key" not in (download[3] or {})


@pytest.mark.parametrize("status", [401, 403])
async def test_a_keyed_feed_refused_without_a_key_is_left_out(hass, aioclient_mock, tmp_path, status) -> None:
    mock_feeds(aioclient_mock, rt_status=status)
    provider = world(hass, tmp_path, key=None)
    # No error: the departures stay those of the timetable, and the feed is not asked again.
    assert await provider.trip_updates() == {}
    assert provider.feed.realtime_urls == ()
    assert provider.feed.alerts_urls == (data.ALERTS_URL,)
    calls = len(aioclient_mock.mock_calls)
    assert await provider.trip_updates() == {}
    assert len(aioclient_mock.mock_calls) == calls


async def test_a_feed_with_no_key_needed_still_fails_loudly(hass, aioclient_mock, tmp_path) -> None:
    # A 403 from a feed the catalogue did not mark as keyed is an error, as before.
    aioclient_mock.get(data.ALERTS_URL, status=403)
    provider = world(hass, tmp_path, key=None)
    with pytest.raises(ProviderError):
        await provider._feed(data.ALERTS_URL)
    assert provider.feed.alerts_urls == (data.ALERTS_URL,)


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


async def test_flow_a_typed_url_skips_the_catalogue(hass, aioclient_mock) -> None:
    result = await _start(hass, "world_gtfs")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "  HTTPS://x.example/g.zip "})
    assert result["step_id"] == "world_url"
    schema = result["data_schema"].schema
    assert {str(k): k.description for k in schema}["gtfs_url"] == {"suggested_value": "HTTPS://x.example/g.zip"}
    assert [str(k) for k in schema] == ["name", "gtfs_url", "realtime_url", "alerts_url"]
    # Nothing was downloaded, the catalogue included.
    assert aioclient_mock.call_count == 0


async def test_flow_a_url_must_be_http(hass, aioclient_mock) -> None:
    result = await _start(hass, "world_gtfs")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "http://x.example/g.zip"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"gtfs_url": "https://x.example/g.zip", "realtime_url": "ftp://x.example/rt", "alerts_url": "x.example/a"},
    )
    assert result["step_id"] == "world_url"
    assert result["errors"] == {"realtime_url": "invalid_url", "alerts_url": "invalid_url"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"gtfs_url": "https://"})
    assert result["errors"] == {"gtfs_url": "invalid_url"}
    assert aioclient_mock.call_count == 0


async def test_flow_adds_a_gtfs_by_its_url_with_no_key(hass, aioclient_mock) -> None:
    mock_feeds(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"provider": "world_gtfs", "api_key": KEY}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": data.GTFS_URL})
    assert result["step_id"] == "world_url"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"gtfs_url": data.GTFS_URL, "realtime_url": data.RT_URL, "alerts_url": data.ALERTS_URL},
    )
    # The same way as a network of the catalogue: the timetable is downloaded behind a progress step.
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "download"
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["step_id"] == "search"
    assert result["description_placeholders"] == {"network": "example.org"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "gare"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"stop": "tram:G1"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"lines": ["R1"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    network_id = "url-" + hashlib.sha1(data.GTFS_URL.encode()).hexdigest()[:12]
    network = result["data"]["network"]
    assert network["id"] == network_id
    assert result["result"].unique_id == f"world_gtfs:{network_id}_tram:G1"
    assert result["title"] == "example.org Gare"
    await hass.async_block_till_done(wait_background_tasks=True)
    # The key typed at setup went to none of these addresses, in no form.
    assert aioclient_mock.mock_calls
    assert not any(KEY in str(call) or "s3cret" in str(call) for call in aioclient_mock.mock_calls)
    # The network is not in the catalogue: the entry loads and reloads from its own data.
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED


def test_a_network_by_its_url_survives_its_saving() -> None:
    network = GtfsNetwork(
        id="url-0123456789ab",
        name="example.org",
        area="",
        gtfs_url="https://x.example/g.zip",
        realtime_urls=("https://x.example/rt",),
        alerts_urls=(),
        bikes_urls=(),
    )
    assert GtfsNetwork.from_dict(json.loads(json.dumps(network.as_dict()))) == network
    assert GtfsNetwork.from_dict(network.as_dict()).bikes_urls == ()


async def test_no_key_for_a_network_by_its_url(hass, tmp_path) -> None:
    network = GtfsNetwork(
        id="url-0123456789ab",
        name="x",
        area="",
        gtfs_url=data.GTFS_URL,
        realtime_urls=(data.RT_URL,),
        alerts_urls=(data.ALERTS_URL,),
        bikes_urls=(),
    )
    provider = create_provider(
        "world_gtfs",
        async_get_clientsession(hass),
        KEY,
        network=network.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )
    for url in (data.GTFS_URL, data.RT_URL, data.ALERTS_URL):
        assert provider._auth(url, download=False) == ({}, {})
        assert provider._auth(url, download=True) == ({}, {})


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


# ── Real time in JSON (SNCB) ──────────────────────────────────────────────────────────────────────────────────────
def json_feed(*entities: dict, timestamp: object = 1798182995) -> bytes:
    return json.dumps(
        {"header": {"gtfsRealtimeVersion": "1.0", "timestamp": timestamp}, "entity": list(entities)}
    ).encode()


def test_a_json_feed_reads_as_its_protobuf_twin() -> None:
    proto = data.feed(
        data.trip_update(
            "e1",
            "t1",
            data.stop_time(1, "G1", delay=120),
            data.stop_time(2, "G2", relationship=1),
            route_id="R1",
            start_date="20261225",
        ),
        data.trip_update("e2", "t2", route_id="R1", relationship=3),
        data.trip_update("e3", "extra", data.stop_time(None, "G1", time=1798183000), route_id="R2", relationship=1),
        data.trip_update("e4", "t5", route_id="R1", delay=-60),
        timestamp=1798182995,
    )
    as_json = json_feed(
        {
            "id": "e1",
            "tripUpdate": {
                "trip": {"tripId": "t1", "scheduleRelationship": 0, "routeId": "R1", "startDate": "20261225"},
                "stopTimeUpdate": [
                    {"stopSequence": 1, "departure": {"delay": 120}, "stopId": "G1"},
                    {"stopSequence": 2, "stopId": "G2", "scheduleRelationship": "SKIPPED"},
                ],
            },
        },
        {"id": "e2", "tripUpdate": {"trip": {"tripId": "t2", "routeId": "R1", "scheduleRelationship": "CANCELED"}}},
        # snake_case and 64-bit numbers as strings are the other spellings of the mapping.
        {
            "id": "e3",
            "trip_update": {
                "trip": {"trip_id": "extra", "route_id": "R2", "schedule_relationship": 1},
                "stop_time_update": [{"departure": {"time": "1798183000"}, "stop_id": "G1"}],
            },
        },
        {"id": "e4", "tripUpdate": {"trip": {"tripId": "t5", "routeId": "R1"}, "delay": -60}},
        {"id": "gone", "isDeleted": True, "tripUpdate": {"trip": {"tripId": "t9"}}},
    )
    assert parse_feed(as_json) == parse_feed(proto)


def test_json_alerts_and_long_numbers() -> None:
    proto = data.feed(
        data.alert("a1", "Travaux", route_id="R2", severity=4, texts={"nl": "Werken", "fr": "Travaux"}),
        timestamp=1798182995,
    )
    expected = parse_feed(proto, ("fr", "en"))
    [period] = expected.alerts[0].periods
    as_json = json_feed(
        {
            "id": "a1",
            "alert": {
                "activePeriod": [{"start": period[0], "end": str(period[1])}],
                "informedEntity": [{"routeId": "R2"}],
                "headerText": {
                    "translation": [{"language": "nl", "text": "Werken"}, {"language": "fr", "text": "Travaux"}]
                },
                "descriptionText": {"translation": [{"language": "fr", "text": "Travaux (détails)"}]},
                "severityLevel": "SEVERE",
            },
        },
        # protobuf.js writes a 64-bit number as its two halves.
        timestamp={"low": 1798182995, "high": 0, "unsigned": True},
    )
    assert parse_feed(as_json, ("fr", "en")) == expected
    # SNCB: no severity, the effect tells the level; the alert is about the whole network.
    sncb = json_feed({"id": "rs:1", "alert": {"informedEntity": [{"agencyId": "nmbssncb"}], "effect": 1}})
    [alert] = parse_feed(sncb).alerts
    assert (alert.level, alert.route_ids, alert.stop_ids, alert.periods) == (3, [], [], [])


def test_a_protobuf_feed_whose_header_length_reads_as_a_brace() -> None:
    """0x0a then a header of 123 bytes (0x7b, "{"): still protobuf."""
    header = data.message(1, data.text(1, "2." + "0" * 113), data.varint(3, 1798182995))
    assert header[:2] == b"\x0a\x7b"
    proto = header + data.trip_update("e1", "t1", route_id="R1", relationship=3)
    feed = parse_feed(proto)
    assert feed.timestamp == 1798182995 and [t.trip_id for t in feed.trip_updates] == ["t1"]


def test_long_numbers() -> None:
    assert _number({"low": 5, "high": 0, "unsigned": False}) == 5
    assert _number({"low": -60, "high": -1, "unsigned": False}) == -60
    assert _number({"low": 0, "high": 1, "unsigned": True}) == 1 << 32
    assert _number("12") == 12 and _number("x") is None and _number(None) is None and _number(1.0) == 1


@pytest.mark.parametrize("body", [b"{not json", b'  {"entity": [1, 2'])
def test_a_broken_json_feed_is_a_decode_error(body: bytes) -> None:
    with pytest.raises(DecodeError):
        parse_feed(body)


def test_a_json_feed_of_the_wrong_shape_reads_as_empty() -> None:
    odd = b'{"entity": 3, "header": [], "x": {"tripUpdate": 1}}'
    assert parse_feed(odd) == parse_feed(b"")
    entity = {"tripUpdate": {"trip": 5, "stopTimeUpdate": {"a": 1}}, "alert": {"activePeriod": 7, "headerText": 2}}
    feed = parse_feed(json_feed(entity, {"alert": {"informedEntity": [3, {"trip": "x"}]}}))
    assert len(feed.trip_updates) == 1 and feed.trip_updates[0].stop_time_updates == []
    assert [a.periods for a in feed.alerts] == [[], []]


async def test_departures_with_a_json_feed(hass, aioclient_mock, tmp_path) -> None:
    """The world provider reads the JSON feed as it reads a protobuf one."""
    late = json_feed(
        {
            "id": "e1",
            "tripUpdate": {
                "trip": {"tripId": "t1", "routeId": "R1", "startDate": data.service_date()},
                "stopTimeUpdate": [{"stopSequence": 1, "stopId": "G1", "departure": {"delay": 120}}],
            },
        }
    )
    mock_feeds(aioclient_mock, rt=late)
    provider = world(hass, tmp_path, key=None)
    updates = await provider.trip_updates()
    assert updates["t1"].stop_time_updates[0].departure_delay == 120
