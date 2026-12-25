"""The GTFS-JP provider (Japan): the networks of the GTFS Data Repository, names, modes, credit, the key kept out."""

from __future__ import annotations

import json

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.public_transport import journeys
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.providers import (
    PROVIDERS,
    GtfsProvider,
    ProviderError,
    Stop,
    create_provider,
    journey_networks,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.gtfs_jp import NETWORKS, GtfsJpProvider
from custom_components.public_transport.providers.odpt import KEY_PARAM
from custom_components.public_transport.providers.odpt import NETWORKS as ODPT_NETWORKS

from . import gtfs_data as data
from .test_journey_entry import _stations, _step, entity_id, metro_zip, setup, toei_zip

KONAN, YAMAGATA, TOYAMA, MANYOSEN, AKECHI, ISE, ASA, TOSADEN, KUMAMOTO_TRAM, KUMAMOTO_DENTETSU = NETWORKS
METRO = ODPT_NETWORKS[1]
ZONE = "Asia/Tokyo"
KEY = "test-key"
HIROSAKI = Stop(id="H1", name="弘前", mode="train")


@pytest.fixture(autouse=True)
def clear_cache(hass, tmp_path):
    """Each test reads into its own folder, and starts without any timetable kept in memory."""
    hass.config.config_dir = str(tmp_path)
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()
    yield
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()


def jp_zip(route_type: int = 2) -> bytes:
    """A feed written as the repository's are: the agency name ends with a space, a platform pair of the same name, a
    name with its English and its kana, a name with its kana only, a line named with an ideographic space (U+3000),
    one with a short name only and one with no name at all.

    H1 and H2 are both 弘前 (en Hirosaki), A1 is 荒砥 (kana only), HP is the station that holds H1 and H2. t1 goes from
    H1 to A1 (line R1), t2 from H2 to A1 (R2), t3 from A1 to H1 (R3).
    """
    start, end = data.service_date(-30, ZONE), data.service_date(30, ZONE)

    def stop_times(trip: str, first: str, last: str, minutes: float) -> list[str]:
        return [
            f"{trip},{data.gtfs_time(minutes, ZONE)},{data.gtfs_time(minutes, ZONE)},{first},1,0",
            f"{trip},{data.gtfs_time(minutes + 9, ZONE)},{data.gtfs_time(minutes + 9, ZONE)},{last},2,1",
        ]

    translations = [
        "stops,stop_name,en,Hirosaki,,,弘前",
        "stops,stop_name,ja-Hrkt,ひろさき,,,弘前",
        "stops,stop_name,ja-Hrkt,あらと,,,荒砥",
        "routes,route_long_name,ja-Hrkt,でぃーえむぶい,,,DMV　海南線",
        "trips,trip_headsign,en,For Hirosaki,,,弘前行き",
    ]
    files = {
        "agency.txt": data._csv(
            "agency_id,agency_name,agency_url,agency_timezone", f'A,"富山地方鉄道株式会社 ",https://example.org,{ZONE}'
        ),
        "stops.txt": data._csv(
            "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station",
            "HP,弘前,40.60,140.46,1,",
            "H1,弘前,40.60,140.46,0,HP",
            "H2,弘前,40.60,140.46,0,HP",
            "A1,荒砥,40.70,140.50,0,",
        ),
        "routes.txt": data._csv(
            "route_id,agency_id,route_short_name,route_long_name,route_type,route_color,route_text_color",
            f"R1,A,,DMV　海南線,{route_type},,",
            f"R2,A,各停,各停,{route_type},F0F0F0,",
            f"R3,A,,,{route_type},,",
        ),
        "trips.txt": data._csv(
            "route_id,service_id,trip_id,trip_headsign,direction_id",
            "R1,DAILY,t1,荒砥,0",
            "R2,DAILY,t2,荒砥,0",
            "R3,DAILY,t3,弘前行き,1",
        ),
        "calendar.txt": data._csv(
            "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date",
            f"DAILY,1,1,1,1,1,1,1,{start},{end}",
        ),
        "stop_times.txt": data._csv(
            "trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type",
            *stop_times("t1", "H1", "A1", 4),
            *stop_times("t2", "H2", "A1", 8),
            *stop_times("t3", "A1", "H1", 12),
        ),
        "translations.txt": data._csv(
            "table_name,field_name,language,translation,record_id,record_sub_id,field_value", *translations
        ),
    }
    return data._zip(files)


def provider_for(hass, tmp_path, network=KONAN, *, language: str | None = "en", key: str | None = None):
    return create_provider(
        "gtfs-jp",
        async_get_clientsession(hass),
        key,
        network=network.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language=language,
    )


def mock_network(aioclient_mock, network=KONAN, *, zip_bytes: bytes | None = None, rt=None) -> None:
    aioclient_mock.get(network.gtfs_url, content=zip_bytes or jp_zip(), headers={"ETag": '"v1"'})
    for url in network.realtime_urls:
        aioclient_mock.get(url, content=rt if rt is not None else data.feed())


def requested(aioclient_mock):
    return [call[1] for call in aioclient_mock.mock_calls]


# ── The list of networks ────────────────────────────────────────────────────────────────────────────────────────────
def test_the_networks() -> None:
    assert [(n.id, n.name, n.area) for n in NETWORKS] == [
        ("konan-railway", "Konan Railway", "Aomori"),
        ("yamagata-railway", "Yamagata Railway (Flower Nagai Line)", "Yamagata"),
        ("toyama-tram", "Toyama Chiho Railway city tram", "Toyama"),
        ("manyosen", "Manyosen", "Takaoka, Toyama"),
        ("akechi-railway", "Akechi Railway", "Gifu"),
        ("ise-railway", "Ise Railway", "Mie"),
        ("asa-coast-railway", "Asa Coast Railway (DMV)", "Tokushima, Kochi"),
        ("tosaden-tram", "Tosaden Kotsu tram", "Kochi"),
        ("kumamoto-tram", "Kumamoto City Tram", "Kumamoto"),
        ("kumamoto-electric-railway", "Kumamoto Electric Railway", "Kumamoto"),
    ]
    assert PROVIDERS["gtfs-jp"] is GtfsJpProvider
    assert (GtfsJpProvider.name, GtfsJpProvider.area, GtfsJpProvider.url) == (
        "GTFS-JP",
        "Japan",
        "https://gtfs-data.jp",
    )
    assert GtfsJpProvider.networks == NETWORKS
    assert GtfsJpProvider.journeys and GtfsJpProvider.needs_network
    assert GtfsJpProvider.api_key_mode == "optional"
    assert issubclass(GtfsJpProvider, GtfsProvider)
    # The timetable of the day, by its redirection.
    assert KONAN.gtfs_url == (
        "https://api.gtfs-data.jp/v2/organizations/hirosakicity/feeds/kounan-tetsudou/files/feed.zip?rid=current"
    )
    assert TOSADEN.gtfs_url.endswith("/tosaden-kotsu/feeds/GTFS-Tosadentraffic_Streetcar/files/feed.zip?rid=current")
    # Real time for the two Toyama trams only; no alerts, and no key, anywhere.
    assert {n.id: n.realtime_urls for n in NETWORKS if n.realtime_urls} == {
        "toyama-tram": ("https://gtfs-rt-files.buscatch.jp/toyama/chitetsu_tram/TripUpdates.pb",),
        "manyosen": ("https://gtfs-rt-files.buscatch.jp/toyama/manyo_line/TripUpdates.pb",),
    }
    assert all(not n.alerts_urls for n in NETWORKS)
    assert not any(GtfsJpProvider.network_needs_key(n) for n in NETWORKS)
    assert KEY_PARAM not in json.dumps([n.as_dict() for n in NETWORKS])
    # Offered by the journeys, after the ODPT ones and before Seibu (read page by page) and the open subway data.
    networks = [(cls.id, n.id) for cls, n in journey_networks()]
    assert [pair for pair in networks if pair[0] == "gtfs-jp"] == [("gtfs-jp", n.id) for n in NETWORKS]
    first = networks.index(("gtfs-jp", NETWORKS[0].id))
    assert networks[first + len(NETWORKS)] == ("seibu", "seibu")


async def test_the_credit_of_each_network(hass) -> None:
    session = async_get_clientsession(hass)
    credits = {n.id: create_provider("gtfs-jp", session, network=n.as_dict()).attribution for n in NETWORKS}
    assert credits["konan-railway"] == "Data: Hirosaki City (弘前市) / GTFS Data Repository (CC BY 4.0)"
    assert credits["kumamoto-tram"] == "Data: 熊本市交通局 / GTFS Data Repository (CC BY 2.1 JP)"
    assert credits["toyama-tram"].endswith("/ GTFS Data Repository (CC0 1.0)")
    assert credits["yamagata-railway"] == "Data: 山形鉄道株式会社 / GTFS Data Repository (CC BY 4.0)"
    assert all(credit.startswith("Data: ") and "GTFS Data Repository (" in credit for credit in credits.values())
    assert len(set(credits.values())) == len(NETWORKS)
    other = {"id": "other", "name": "Other", "area": "Japan", "gtfs_url": "https://api.gtfs-data.jp/x.zip"}
    assert create_provider("gtfs-jp", session, network=other).attribution == "Data: Other / GTFS Data Repository"


async def test_stored_network_or_the_one_of_the_list(hass) -> None:
    stored = {**KONAN.as_dict(), "gtfs_url": "https://old.example/konan.zip", "name": "Old"}
    provider = create_provider("gtfs-jp", async_get_clientsession(hass), network=stored)
    assert provider.feed == KONAN


# ── Names ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_names_in_english_keep_the_japanese_when_there_is_no_english(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    # Hirosaki has its English name; the two platforms are listed, not the station that holds them.
    stops = await provider.search_stops("hirosaki")
    assert [(s.id, s.name, s.mode) for s in stops] == [("H1", "Hirosaki", "train"), ("H2", "Hirosaki", "train")]
    # Araito has the kana only: the English text keeps the Japanese name, never the kana, never an empty name.
    assert [(s.id, s.name) for s in await provider.search_stops("荒砥")] == [("A1", "荒砥")]
    # The station that holds the platforms (HP, location_type 1) is no stop.
    assert {name for name, *_ in provider._static.stops.values()} == {"Hirosaki", "荒砥"}
    lines = await provider.lines()
    assert {i: line.short_name for i, line in lines.items()} == {"R1": "DMV 海南線", "R2": "各停", "R3": "R3"}
    # A long name that is the short one again is dropped (R2), as is the one a line with no short name has as its name.
    assert [line.long_name for line in lines.values()] == [None, None, None]
    # A headsign is translated like the names (the one of t3 has its English text; the others are the stop's own name).
    assert (await provider.destinations([Stop("A1", "荒砥", "train")])) == {"train:A1": ["For Hirosaki"]}


async def test_every_language_finds_a_stop(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock)
    for language in ("en", "ja"):
        gtfs_module._STATIC.clear()
        provider = provider_for(hass, tmp_path, language=language)
        for query in ("弘前", "ひろさき", "hirosaki", "HIROSAKI"):
            assert [s.id for s in await provider.search_stops(query)] == ["H1", "H2"], (language, query)
        for query in ("荒砥", "あらと"):
            assert [s.id for s in await provider.search_stops(query)] == ["A1"], (language, query)
        assert await provider.search_stops("かなり") == []
    # In Japanese, the names are the Japanese ones.
    assert [s.name for s in await provider.search_stops("hirosaki")] == ["弘前", "弘前"]
    assert provider._static.language == "ja"
    lines = await provider.lines()
    assert lines["R1"].short_name == "DMV 海南線"


async def test_a_line_without_a_name_has_its_id(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    found = await provider.lines_at_stop(Stop("A1", "荒砥", "train"))
    assert sorted(line.short_name for line in found) == sorted(["R3", "DMV 海南線", "各停"])
    assert await provider.served_lines([HIROSAKI]) == {"train:H1": ["DMV 海南線", "R3"]}


# ── Modes ───────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("network", "mode"),
    [(TOYAMA, "tram"), (MANYOSEN, "bus"), (ASA, "bus"), (KONAN, "bus"), (KUMAMOTO_TRAM, "bus")],
)
async def test_only_toyama_has_its_mode_corrected(hass, aioclient_mock, tmp_path, network, mode) -> None:
    """A file declaring every line a bus: Toyama's trams are trams, the others (the DMV is one) are left as declared."""
    mock_network(aioclient_mock, network, zip_bytes=jp_zip(route_type=3))
    provider = provider_for(hass, tmp_path, network)
    assert {s.mode for s in await provider.search_stops("荒砥")} == {mode}
    assert {line.mode for line in (await provider.lines()).values()} == {mode}
    assert {line.mode for line in await provider.lines_at_stop(Stop("A1", "荒砥", mode))} == {mode}
    # The journeys read the same lines; and the corrected mode is the one kept on disk and read back.
    assert {line.mode for line in (await provider.timetable()).lines.values()} == {mode}
    gtfs_module._STATIC.clear()
    again = provider_for(hass, tmp_path, network)
    assert {s.mode for s in await again.search_stops("荒砥")} == {mode}
    assert {line.mode for line in (await again.lines()).values()} == {mode}


async def test_the_declared_mode_is_kept_elsewhere(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock, TOYAMA, zip_bytes=jp_zip(route_type=0))
    provider = provider_for(hass, tmp_path, TOYAMA)
    assert {line.mode for line in (await provider.lines()).values()} == {"tram"}
    mock_network(aioclient_mock, ISE, zip_bytes=jp_zip(route_type=2))
    assert {line.mode for line in (await provider_for(hass, tmp_path, ISE).lines()).values()} == {"train"}


# ── Timetable and real time ─────────────────────────────────────────────────────────────────────────────────────────
async def test_departures_from_the_timetable(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    stops = await provider.search_stops("弘前")
    result = await provider.departures(stops)
    assert [(d.trip_id, d.line, d.destination, d.realtime) for d in result["train:H1"]] == [
        ("t1", "DMV 海南線", "荒砥", False)
    ]
    assert [(d.trip_id, d.line) for d in result["train:H2"]] == [("t2", "各停")]
    assert provider._static.timezone == "Asia/Tokyo"
    # The file of the day asked for with its query, once; no key, no header.
    [call] = requested(aioclient_mock)
    assert (call.host, call.path, dict(call.query)) == (
        "api.gtfs-data.jp",
        "/v2/organizations/hirosakicity/feeds/kounan-tetsudou/files/feed.zip",
        {"rid": "current"},
    )
    assert not aioclient_mock.mock_calls[0][3]
    assert (tmp_path / "gtfs-jp-konan-railway.zip").is_file()
    assert await provider.alerts() == []
    assert len(requested(aioclient_mock)) == 1


async def test_real_time_of_a_toyama_tram_and_its_failures(hass, aioclient_mock, tmp_path) -> None:
    rt = data.feed(data.trip_update("e1", "t1", data.stop_time(1, "H1", delay=120), route_id="R1"))
    mock_network(aioclient_mock, TOYAMA, rt=rt)
    provider = provider_for(hass, tmp_path, TOYAMA)
    stops = await provider.search_stops("hirosaki")
    departure = (await provider.departures(stops))["tram:H1"][0]
    assert (departure.trip_id, departure.realtime, departure.delay) == ("t1", True, 2)
    # An empty feed, a broken one and a server in failure: the timetable, as for the other networks.
    for body in (data.feed(), b"not a feed", None):
        aioclient_mock.clear_requests()
        mock_network(aioclient_mock, TOYAMA, rt=body) if body is not None else aioclient_mock.get(
            TOYAMA.realtime_urls[0], status=500
        )
        aioclient_mock.get(TOYAMA.gtfs_url, content=jp_zip(), headers={"ETag": '"v1"'})
        departure = (await provider.departures(stops))["tram:H1"][0]
        assert (departure.trip_id, departure.realtime) == ("t1", False)


# ── The key ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_key_is_never_sent_to_gtfs_jp(hass, aioclient_mock, tmp_path) -> None:
    mock_network(aioclient_mock, TOYAMA)
    provider = provider_for(hass, tmp_path, TOYAMA, key=KEY)
    await provider.departures(await provider.search_stops("hirosaki"))
    assert len(requested(aioclient_mock)) == 2  # the timetable and its real time
    assert all(not url.query.get(KEY_PARAM) and KEY not in str(url) for url in requested(aioclient_mock))
    assert all(not call[3] for call in aioclient_mock.mock_calls)
    assert provider.redact(f"https://x.example/?k={KEY}") == "https://x.example/?k=***"


def mixed_world(aioclient_mock) -> None:
    """Tokyo Metro (ODPT, a key) and the Toyama tram (GTFS-JP, with real time): the timetables of the journeys tests."""
    aioclient_mock.get(TOYAMA.gtfs_url, content=toei_zip(), headers={"ETag": '"v1"'})
    aioclient_mock.get(TOYAMA.realtime_urls[0], content=data.feed())
    aioclient_mock.get(METRO.gtfs_url, content=metro_zip(), headers={"ETag": '"v1"'})
    aioclient_mock.get(METRO.alerts_urls[0], content=data.feed())


def assert_key_only_for_odpt(aioclient_mock, *, calls: int | None = None) -> None:
    """The key is in the address of api.odpt.org alone; the other servers get no query and no header."""
    urls = requested(aioclient_mock)
    assert urls
    for url in urls:
        if url.host == "api.odpt.org":
            assert url.query[KEY_PARAM] == KEY
        else:
            assert KEY not in str(url) and KEY_PARAM not in url.query, url
    assert all(not call[3] for call in aioclient_mock.mock_calls)
    if calls is not None:
        assert len(urls) == calls


async def _journey_flow(hass, companies: list[str], *, start: str = "gtfs-jp", key: str | None = None):
    """The flow from the first step (provider `start`, `key`) to the companies' step, and the companies chosen."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": start, **({"api_key": key} if key else {})})
    # The menu: both providers' networks combine into journeys.
    assert (result["type"], result["step_id"], result["menu_options"]) == (
        FlowResultType.MENU,
        "scope",
        ["station", "journey", "network_entry"],
    )
    result = await _step(hass, result, {"next_step_id": "journey"})
    assert result["step_id"] == "journey"
    return await _step(hass, result, {"companies": companies})


async def test_a_journey_over_odpt_and_gtfs_jp_from_gtfs_jp(hass, aioclient_mock) -> None:
    """From GTFS-JP, which asks for no key, an ODPT company asks for it: typed on the first step, the choice is kept."""
    mixed_world(aioclient_mock)
    both = ["gtfs-jp:toyama-tram", "odpt:tokyo-metro"]
    result = await _journey_flow(hass, both)
    assert (result["step_id"], result["errors"]) == ("user", {"api_key": "api_key_required"})
    assert aioclient_mock.call_count == 0
    # The key typed with GTFS-JP still the provider: back to the companies already chosen, then on.
    result = await _step(hass, result, {"provider": "gtfs-jp", "api_key": f"  {KEY} "})
    assert result["step_id"] == "journey"
    assert result["data_schema"]({})["companies"] == both
    result = await _step(hass, result, {"companies": both})
    assert result["step_id"] == "origin_search"
    result = await _stations(hass, result, "alpha", "delta")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.data["api_key"] == KEY
    assert [(c["provider"], c["network"]["id"]) for c in entry.data["companies"]] == [
        ("gtfs-jp", "toyama-tram"),
        ("odpt", "tokyo-metro"),
    ]
    assert entry.data["origin"]["stops"] == [["gtfs-jp:toyama-tram", "A"]]
    assert_key_only_for_odpt(aioclient_mock)
    # Set up: the Toyama real time is asked for, the metro's alerts too, and the key still goes to the metro alone.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert {u.host for u in requested(aioclient_mock)} == {
        "api.odpt.org",
        "gtfs-rt-files.buscatch.jp",
        "api.gtfs-data.jp",
    }
    assert_key_only_for_odpt(aioclient_mock)
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["departures"]
    assert state.attributes["attribution"].startswith("Data: ")


async def test_a_journey_over_both_started_from_odpt(hass, aioclient_mock) -> None:
    mixed_world(aioclient_mock)
    both = ["odpt:tokyo-metro", "gtfs-jp:toyama-tram"]
    result = await _journey_flow(hass, both, start="odpt", key=KEY)
    assert result["step_id"] == "origin_search"
    result = await _stations(hass, result, "alpha", "delta")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    assert_key_only_for_odpt(aioclient_mock)
    assert {u.host for u in requested(aioclient_mock)} == {
        "api.odpt.org",
        "gtfs-rt-files.buscatch.jp",
        "api.gtfs-data.jp",
    }


async def test_a_journey_over_gtfs_jp_alone_needs_no_key(hass, aioclient_mock) -> None:
    """No key asked for; one added afterwards in the options is kept, and sent to none of these servers."""
    mixed_world(aioclient_mock)
    result = await _journey_flow(hass, ["gtfs-jp:toyama-tram"])
    assert result["step_id"] == "origin_search"
    result = await _stations(hass, result, "alpha", "charlie")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert "api_key" not in entry.data
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["step_id"] == "journey"
    await hass.config_entries.options.async_configure(
        options["flow_id"], {"scan_interval": 60, "max_departures": 3, "api_key": KEY}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["api_key"] == KEY
    assert {provider.api_key for provider in entry.runtime_data.providers} == {KEY}
    await entry.runtime_data.async_refresh()
    assert requested(aioclient_mock)
    assert all(url.host != "api.odpt.org" and KEY not in str(url) for url in requested(aioclient_mock))
    assert all(not call[3] for call in aioclient_mock.mock_calls)


async def test_the_key_of_a_mixed_journey_changed_in_the_options(hass, aioclient_mock) -> None:
    mixed_world(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alpha → Delta",
        unique_id="journey_mixed",
        data={
            "kind": "journey",
            "companies": [
                {"provider": "gtfs-jp", "network": TOYAMA.as_dict()},
                {"provider": "odpt", "network": METRO.as_dict()},
            ],
            "origin": {"name": "Alpha", "stops": [["gtfs-jp:toyama-tram", "A"]]},
            "destination": {"name": "Delta", "stops": [["odpt:tokyo-metro", "D"]]},
            "api_key": "old-key",
        },
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert all(url.query.get(KEY_PARAM) == "old-key" for url in requested(aioclient_mock) if url.host == "api.odpt.org")
    aioclient_mock.mock_calls.clear()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "max_departures": 3, "api_key": KEY}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [p.id for p in entry.runtime_data.providers] == ["gtfs-jp", "odpt"]
    assert {p.api_key for p in entry.runtime_data.providers} == {KEY}
    assert_key_only_for_odpt(aioclient_mock)
    # The key removed: the metro is then asked for without it, the other server as before.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "max_departures": 3, "api_key": ""}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert {p.api_key for p in entry.runtime_data.providers} == {None}


# ── The stop flow ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_flow_of_a_network(hass, aioclient_mock) -> None:
    mock_network(aioclient_mock, TOYAMA, zip_bytes=jp_zip(route_type=3))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "gtfs-jp"})
    assert (result["type"], result["step_id"], result["menu_options"]) == (
        FlowResultType.MENU,
        "scope",
        ["station", "journey", "network_entry"],
    )
    result = await _step(hass, result, {"next_step_id": "station"})
    assert result["step_id"] == "operator"
    options = result["data_schema"].schema["network"].config["options"]
    # No key for any of them.
    assert [(o["value"], o["label"]) for o in options][:3] == [
        ("konan-railway", "Konan Railway — Aomori"),
        ("yamagata-railway", "Yamagata Railway (Flower Nagai Line) — Yamagata"),
        ("toyama-tram", "Toyama Chiho Railway city tram — Toyama"),
    ]
    assert not any("API key" in o["label"] for o in options)
    assert aioclient_mock.call_count == 0
    result = await _step(hass, result, {"network": "toyama-tram"})
    assert (result["step_id"], result["description_placeholders"]) == (
        "search",
        {"network": "Toyama Chiho Railway city tram"},
    )
    result = await _step(hass, result, {"query": "ひろさき"})
    labels = {o["value"]: o["label"] for o in result["data_schema"].schema["stop"].config["options"]}
    assert labels == {
        "tram:H1": "Hirosaki · Tram · DMV 海南線, R3 · → For Hirosaki / 荒砥",
        "tram:H2": "Hirosaki · Tram · 各停 · → 荒砥",
    }
    result = await _step(hass, result, {"stop": "tram:H1"})
    result = await _step(hass, result, {"lines": ["R1"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "gtfs-jp:toyama-tram_tram:H1"
    assert result["data"]["provider"] == "gtfs-jp"
    assert result["data"]["mode"] == "tram"
    assert result["data"]["network"] == TOYAMA.as_dict()
    assert "api_key" not in result["data"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.toyama_chiho_railway_city_tram_hirosaki_next_departure")
    assert state.attributes["attribution"] == "Data: 富山地方鉄道株式会社 / GTFS Data Repository (CC0 1.0)"
    assert state.attributes["provider"] == "gtfs-jp"
    assert state.attributes["mode"] == "tram"
    assert [d["line"] for d in state.attributes["departures"]] == ["DMV 海南線"]
    # The timetable was downloaded once, for the flow and for the coordinator.
    assert len([u for u in requested(aioclient_mock) if str(u) == TOYAMA.gtfs_url]) == 1


async def test_a_network_that_cannot_be_reached(hass, aioclient_mock, tmp_path) -> None:
    aioclient_mock.get(KONAN.gtfs_url, status=500)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "gtfs-jp"})
    result = await _step(hass, result, {"next_step_id": "station"})
    result = await _step(hass, result, {"network": "konan-railway"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "cannot_connect")
    with pytest.raises(ProviderError):
        await provider_for(hass, tmp_path, KONAN).prepare()
