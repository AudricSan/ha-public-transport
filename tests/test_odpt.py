"""The ODPT provider (Japan): translated names, the key sent to the servers that ask for it, the credit, the setup."""

from __future__ import annotations

import json
from urllib.parse import quote, quote_plus

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.public_transport import provider_options
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics
from custom_components.public_transport.providers import (
    PROVIDERS,
    ProviderAuthError,
    ProviderError,
    Stop,
    create_provider,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.japan import JapanProvider
from custom_components.public_transport.providers.odpt import (
    CREDIT,
    KEY_PARAM,
    NETWORKS,
    TOEI_CREDIT,
    OdptProvider,
)

from . import gtfs_data as data

TOEI, METRO, MIR, TWR, TAMA, YOKOHAMA, KYOTO = NETWORKS
KASUGA = Stop(id="K1", name="春日", mode="metro")
KEY = "test-key"


@pytest.fixture(autouse=True)
def clear_cache(hass, tmp_path):
    """Each test reads into its own folder, and starts without any timetable kept in memory."""
    hass.config.config_dir = str(tmp_path)
    gtfs_module._STATIC.clear()
    gtfs_module._LOCKS.clear()
    yield
    gtfs_module._STATIC.clear()
    gtfs_module._LOCKS.clear()


def provider_for(hass, tmp_path, network=TOEI, *, language: str | None = "en", key: str | None = None):
    return create_provider(
        "odpt",
        async_get_clientsession(hass),
        key,
        network=network.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language=language,
    )


def mock_operator(aioclient_mock, network=TOEI, *, zip_bytes: bytes | None = None, rt=None, alerts=None) -> None:
    aioclient_mock.get(network.gtfs_url, content=zip_bytes or data.gtfs_zip_japan(), headers={"ETag": '"v1"'})
    for url in network.realtime_urls:
        aioclient_mock.get(url, content=rt if rt is not None else data.feed())
    for url in network.alerts_urls:
        aioclient_mock.get(url, content=alerts if alerts is not None else data.feed())


def requested(aioclient_mock):
    return [call[1] for call in aioclient_mock.mock_calls]


# ── The list of operators ───────────────────────────────────────────────────────────────────────────────────────────
def test_the_operators() -> None:
    assert [n.id for n in NETWORKS] == [
        "toei",
        "tokyo-metro",
        "mir",
        "twr",
        "tama-monorail",
        "yokohama-subway",
        "kyoto-subway",
    ]
    assert PROVIDERS["odpt"] is OdptProvider
    assert OdptProvider.networks == NETWORKS
    assert TOEI.gtfs_url == "https://api-public.odpt.org/api/v4/files/Toei/data/Toei-Train-GTFS.zip"
    assert TOEI.realtime_urls == ("https://api-public.odpt.org/api/v4/gtfs/realtime/toei_odpt_train_trip_update",)
    assert METRO.realtime_urls == ()
    assert METRO.alerts_urls == ("https://api.odpt.org/api/v4/gtfs/realtime/tokyometro_odpt_train_alert",)
    assert YOKOHAMA.gtfs_url == "https://api.odpt.org/api/v4/files/odpt/YokohamaMunicipal/Train.zip?date=current"
    assert KYOTO.realtime_urls == KYOTO.alerts_urls == ()
    # The key is needed by every operator of api.odpt.org, and by Toei alone no.
    assert [OdptProvider.network_needs_key(n) for n in NETWORKS] == [False, True, True, True, True, True, True]
    # Nothing of a key in what is stored for an entry.
    assert KEY_PARAM not in json.dumps([n.as_dict() for n in NETWORKS])


@pytest.mark.parametrize(
    ("language", "expected"),
    [(None, "en"), ("en", "en"), ("fr", "en"), ("pt-BR", "en"), ("ja", "ja"), ("JA", "ja")],
)
async def test_names_in_japanese_for_a_japanese_home_assistant(hass, tmp_path, language, expected) -> None:
    assert provider_for(hass, tmp_path, language=language)._names_language == expected


async def test_home_assistant_language_reaches_the_provider(hass) -> None:
    hass.config.language = "ja"
    assert provider_options(hass, None)["language"] == "ja"


def test_no_bikes_from_the_french_catalogue() -> None:
    assert not [p.id for p in PROVIDERS.values() if issubclass(p, JapanProvider) and p.has_mobility]


async def test_stored_network_or_the_one_of_the_list(hass, tmp_path) -> None:
    """An operator of the list is read from the list (a corrected address reaches the old entries), else as stored."""
    stored = {**TOEI.as_dict(), "gtfs_url": "https://old.example/toei.zip", "realtime_urls": [], "name": "Old"}
    provider = create_provider("odpt", async_get_clientsession(hass), network=stored)
    assert provider.feed == TOEI
    assert provider.network == TOEI.as_dict()
    other = {"id": "other", "name": "Other", "area": "Japan", "gtfs_url": "https://api.odpt.org/x.zip"}
    provider = create_provider("odpt", async_get_clientsession(hass), network=other)
    assert provider.feed.gtfs_url == "https://api.odpt.org/x.zip"
    assert provider.feed.name == "Other"


# ── Translations ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("record_ids", [False, True])
async def test_names_translated_into_english(hass, aioclient_mock, tmp_path, record_ids) -> None:
    mock_operator(aioclient_mock, zip_bytes=data.gtfs_zip_japan(record_ids=record_ids))
    provider = provider_for(hass, tmp_path)
    stops = await provider.search_stops("kasuga")
    # Both platforms: a record id wins over the original text, which still translates the stops without one.
    assert [(s.id, s.name) for s in stops] == [("K1", "Kasuga"), ("K2", "Kasuga by value" if record_ids else "Kasuga")]
    assert [s.mode for s in stops] == ["metro", "metro"]
    # Nothing to translate Hakusan: the original name stays.
    assert [s.name for s in await provider.search_stops("白山")] == ["白山"]
    assert await provider.served_lines(stops[:1]) == {"metro:K1": ["Mita Line"]}
    assert await provider.destinations(stops) == {
        "metro:K1": ["Nishi-Takashimadaira"],
        "metro:K2": ["目黒"],
    }
    lines = await provider.lines_at_stop(stops[0])
    assert [(line.short_name, line.long_name) for line in lines] == [("Mita Line", None)]
    departures = (await provider.departures([stops[0], stops[1]]))["metro:K1"]
    assert [(d.line, d.destination, d.realtime) for d in departures] == [("Mita Line", "Nishi-Takashimadaira", False)]


async def test_names_in_japanese_found_by_every_language(hass, aioclient_mock, tmp_path) -> None:
    mock_operator(aioclient_mock)
    provider = provider_for(hass, tmp_path, language="ja")
    # The names are the Japanese ones, found by the original name, the English one and the hiragana one.
    for query in ("春日", "kasuga", "KASUGA", "かすが"):
        assert [(s.id, s.name) for s in await provider.search_stops(query)] == [("K1", "春日"), ("K2", "春日")], query
    assert await provider.search_stops("shinjuku") == []
    assert await provider.destinations([KASUGA]) == {"metro:K1": ["西高島平"]}
    assert (await provider.lines_at_stop(KASUGA))[0].short_name == "三田線"
    # And with the names in English, the Japanese ones still find the stop.
    gtfs_module._STATIC.clear()
    english = provider_for(hass, tmp_path)
    assert [s.name for s in await english.search_stops("春日")] == ["Kasuga", "Kasuga"]


async def test_zip_without_translations(hass, aioclient_mock, tmp_path) -> None:
    mock_operator(aioclient_mock, zip_bytes=data.gtfs_zip_japan(translations=False))
    stops = await provider_for(hass, tmp_path).search_stops("春日")
    assert [s.name for s in stops] == ["春日", "春日"]


async def test_language_change_reads_the_zip_again(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    mock_operator(aioclient_mock)
    reads = []
    load = gtfs_module.GtfsStatic.load
    monkeypatch.setattr(gtfs_module.GtfsStatic, "load", lambda *a: reads.append(a[-1]) or load(*a))

    async def names(language):
        return [s.name for s in await provider_for(hass, tmp_path, language=language).search_stops("春日")][:1]

    assert await names("en") == ["Kasuga"]
    # The timetable of the English names is in memory: Japanese ones are read from the zip.
    assert await names("ja") == ["春日"]
    assert reads == ["en", "ja"]
    assert gtfs_module._STATIC[tmp_path / "odpt-toei.zip"][1].language == "ja"
    # After a restart, the one kept on disk is in Japanese: English is read from the zip, then kept.
    gtfs_module._STATIC.clear()
    assert await names("en") == ["Kasuga"]
    assert reads == ["en", "ja", "en"]
    gtfs_module._STATIC.clear()
    assert await names("en") == ["Kasuga"]
    assert reads == ["en", "ja", "en"]
    # The zip was downloaded once.
    assert len([u for u in requested(aioclient_mock) if str(u) == TOEI.gtfs_url]) == 1


async def test_cache_keeps_the_language_and_the_other_names(hass, aioclient_mock, tmp_path) -> None:
    mock_operator(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    provider.follow([KASUGA])
    await provider.departures([KASUGA])
    path = tmp_path / "odpt-toei.cache.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert gtfs_module.CACHE_VERSION == 3
    assert raw["format"] == 3
    assert raw["static"]["language"] == "en"
    assert raw["static"]["aliases"]["K1"] == ["春日", "Kasuga", "かすが"]
    version = gtfs_module._file_version(tmp_path / "odpt-toei.zip")
    back = gtfs_module._read_cache(path, version, "en")
    assert back is not None
    assert (back.language, back.aliases, back.stops) == (
        provider._static.language,
        provider._static.aliases,
        provider._static.stops,
    )
    # Another language, or the format of the versions before: read from the zip.
    assert gtfs_module._read_cache(path, version, "ja") is None
    assert gtfs_module._read_cache(path, version) is None
    raw["format"] = 2
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert gtfs_module._read_cache(path, version, "en") is None


async def test_files_do_not_meet_those_of_the_catalogue(hass, aioclient_mock, tmp_path) -> None:
    """A dataset of the catalogue named like an operator keeps its own files."""
    mock_operator(aioclient_mock)
    await provider_for(hass, tmp_path).prepare()
    assert (tmp_path / "odpt-toei.zip").is_file()
    assert (tmp_path / "odpt-toei.json").is_file()
    assert not (tmp_path / "toei.zip").exists()
    aioclient_mock.get(data.GTFS_URL, content=data.gtfs_zip())
    other = create_provider(
        "gtfs",
        async_get_clientsession(hass),
        network={**data.NETWORK, "id": "toei"},
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )
    assert [s.name for s in await other.search_stops("gare")] == ["Gare", "Gare"]
    assert (tmp_path / "toei.zip").is_file()
    assert (tmp_path / "toei.cache.json").is_file()
    assert [s.name for s in await provider_for(hass, tmp_path).search_stops("春日")] == ["Kasuga", "Kasuga"]


# ── Real time, alerts, no real time ─────────────────────────────────────────────────────────────────────────────────
async def test_real_time_with_translated_names(hass, aioclient_mock, tmp_path) -> None:
    rt = data.feed(data.trip_update("e1", "t1", data.stop_time(1, "K1", delay=120), route_id="R1"))
    mock_operator(aioclient_mock, rt=rt)
    result = await provider_for(hass, tmp_path).departures([KASUGA])
    departure = result["metro:K1"][0]
    assert (departure.line, departure.destination, departure.realtime, departure.delay) == (
        "Mita Line",
        "Nishi-Takashimadaira",
        True,
        2,
    )


@pytest.mark.parametrize(("language", "title"), [("en", "Suspended"), ("ja", "運休"), ("fr", "Suspended")])
async def test_alerts_in_the_language(hass, aioclient_mock, tmp_path, language, title) -> None:
    alerts = data.feed(data.alert("a1", "x", route_id="R1", texts={"ja": "運休", "en": "Suspended"}))
    mock_operator(aioclient_mock, alerts=alerts)
    found = await provider_for(hass, tmp_path, language=language).alerts()
    assert [(a.title, a.line_ids) for a in found] == [(title, ("R1",))]


async def test_operator_without_real_time(hass, aioclient_mock, tmp_path) -> None:
    """The timetable alone: no feed is asked for (an unregistered address would fail the test)."""
    mock_operator(aioclient_mock, KYOTO)
    provider = provider_for(hass, tmp_path, KYOTO, key=KEY)
    result = await provider.departures([KASUGA])
    assert [(d.trip_id, d.realtime) for d in result["metro:K1"]] == [("t1", False)]
    assert await provider.alerts() == []
    assert len(requested(aioclient_mock)) == 1
    assert requested(aioclient_mock)[0].query["date"] == "current"
    assert requested(aioclient_mock)[0].query[KEY_PARAM] == KEY


# ── The key ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_key_goes_to_api_odpt_org_only(hass, aioclient_mock, tmp_path) -> None:
    mock_operator(aioclient_mock, METRO)
    mock_operator(aioclient_mock, YOKOHAMA)
    mock_operator(aioclient_mock, TOEI)
    for network in (METRO, YOKOHAMA, TOEI):
        provider = provider_for(hass, tmp_path, network, key=KEY)
        await provider.departures([KASUGA])
        await provider.alerts()
    by_host: dict[str, list] = {}
    for url in requested(aioclient_mock):
        by_host.setdefault(url.host, []).append(url)
    assert len(by_host["api.odpt.org"]) == 5  # metro: zip, alerts; Yokohama: zip, trip updates, alerts
    assert all(url.query[KEY_PARAM] == KEY for url in by_host["api.odpt.org"])
    # The date of the files of the year is kept next to the key.
    zips = [u for u in by_host["api.odpt.org"] if u.path.endswith("Train.zip")]
    assert [dict(u.query) for u in zips] == [{"date": "current", KEY_PARAM: KEY}]
    # Never to the public server (Toei: zip, trip updates, alerts), however the key was typed.
    assert len(by_host["api-public.odpt.org"]) == 3
    assert all(not url.query for url in by_host["api-public.odpt.org"])
    # No header of key either.
    assert all(not call[3] for call in aioclient_mock.mock_calls)


async def test_the_key_is_kept_out_of_what_is_stored(hass, aioclient_mock, tmp_path) -> None:
    mock_operator(aioclient_mock, METRO)
    provider = provider_for(hass, tmp_path, METRO, key=KEY)
    provider.follow([KASUGA])
    await provider.departures([KASUGA])
    await provider.alerts()
    assert KEY not in json.dumps(provider.network)
    assert KEY not in json.dumps(provider.feed.as_dict())
    for path in tmp_path.glob("*.json"):
        assert KEY not in path.read_text(encoding="utf-8"), path.name
    assert json.loads((tmp_path / "odpt-tokyo-metro.json").read_text(encoding="utf-8"))["url"] == METRO.gtfs_url


@pytest.mark.parametrize("key", [KEY, "test-key+/ é&=%"])
async def test_the_key_is_kept_out_of_the_errors(hass, aioclient_mock, tmp_path, key) -> None:
    """The client's errors quote the URL: the key is hidden from the message, and from the error it came from."""
    forms = [key, quote(key, safe=""), quote_plus(key), quote(key)]
    failure = aiohttp.ClientError(f"Cannot connect to host api.odpt.org ssl:default [{' | '.join(forms)}]")
    aioclient_mock.get(METRO.gtfs_url, exc=failure)
    aioclient_mock.get(METRO.alerts_urls[0], exc=failure)
    provider = provider_for(hass, tmp_path, METRO, key=key)
    for call in (provider.prepare(), provider._feed(METRO.alerts_urls[0])):
        with pytest.raises(ProviderError) as caught:
            await call
        shown = str(caught.value)
        assert "Cannot connect to host api.odpt.org" in shown
        assert not any(form in shown for form in forms), shown
        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__
    # The other providers keep chaining the failure.
    aioclient_mock.get(data.GTFS_URL, exc=failure)
    plain = create_provider("gtfs", async_get_clientsession(hass), network=data.NETWORK, cache_dir=tmp_path)
    with pytest.raises(ProviderError) as caught:
        await plain.prepare()
    assert caught.value.__cause__ is failure


async def test_a_key_refused(hass, aioclient_mock, tmp_path) -> None:
    aioclient_mock.get(METRO.gtfs_url, status=403)
    aioclient_mock.get(METRO.alerts_urls[0], status=401)
    # With a key: refused.
    provider = provider_for(hass, tmp_path, METRO, key=KEY)
    with pytest.raises(ProviderAuthError):
        await provider.prepare()
    with pytest.raises(ProviderAuthError):
        await provider._feed(METRO.alerts_urls[0])
    # Without one, ODPT answers 403 too: an error, but no key to blame.
    for call in (
        provider_for(hass, tmp_path, METRO).prepare(),
        provider_for(hass, tmp_path, METRO)._feed(METRO.alerts_urls[0]),
    ):
        with pytest.raises(ProviderError) as caught:
            await call
        assert not isinstance(caught.value, ProviderAuthError)
    # Toei is served without the key: a refusal there is not the key's.
    aioclient_mock.get(TOEI.gtfs_url, status=403)
    with pytest.raises(ProviderError) as caught:
        await provider_for(hass, tmp_path, TOEI, key=KEY).prepare()
    assert not isinstance(caught.value, ProviderAuthError)


async def test_gtfs_provider_unchanged(hass, aioclient_mock, tmp_path) -> None:
    """Bearer key on the real-time feeds only, no translation (whatever the language), errors as before."""
    aioclient_mock.get(data.GTFS_URL, content=data.gtfs_zip_japan(), headers={"ETag": '"v1"'})
    aioclient_mock.get(data.RT_URL, content=data.feed())
    aioclient_mock.get(data.ALERTS_URL, content=data.alert("a1", "Travaux", route_id="R1"))
    provider = create_provider(
        "gtfs",
        async_get_clientsession(hass),
        "secret",
        network=data.NETWORK,
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="ja",
    )
    assert provider.attribution == "Data: Réseau Test open data"
    assert [s.name for s in await provider.search_stops("春日")] == ["春日", "春日"]
    assert await provider.search_stops("kasuga") == []
    assert provider._static.language is None
    assert provider._static.aliases == {}
    assert (await provider.lines())["R1"].short_name == "三田線"
    assert [a.title for a in await provider.alerts()] == ["Travaux"]
    calls = {str(call[1]): call[3] for call in aioclient_mock.mock_calls}
    assert not calls[data.GTFS_URL].get("Authorization")
    assert calls[data.ALERTS_URL] == {"Authorization": "Bearer secret"}
    assert (tmp_path / "reseau-test.zip").is_file()
    assert json.loads((tmp_path / "reseau-test.cache.json").read_text(encoding="utf-8"))["static"]["language"] is None
    # An answer 401 or 403 is a plain error, with or without a key.
    aioclient_mock.clear_requests()
    aioclient_mock.get(data.ALERTS_URL, status=403)
    with pytest.raises(ProviderError) as caught:
        await provider._feed(data.ALERTS_URL)
    assert not isinstance(caught.value, ProviderAuthError)


# ── Credit ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_attribution(hass) -> None:
    session = async_get_clientsession(hass)
    assert create_provider("odpt", session, network=TOEI.as_dict()).attribution == TOEI_CREDIT
    for network in NETWORKS[1:]:
        assert create_provider("odpt", session, network=network.as_dict()).attribution == CREDIT
    assert TOEI_CREDIT.endswith("(CC BY 4.0)")
    assert "do not contact the operator about this data" in CREDIT
    # The other providers keep their credit.
    assert create_provider("star", session).attribution == "Data: STAR open data"


def toei_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Toei Subway Kasuga",
        unique_id="odpt:toei_metro:K1",
        data={
            "provider": "odpt",
            "api_key": KEY,
            "network": TOEI.as_dict(),
            "stop_id": "K1",
            "stop_name": "Kasuga",
            "stop_city": None,
            "mode": "metro",
            "line_names": {"R1": "Mita Line"},
        },
        options={"lines": ["R1"]},
    )


async def test_entry_credit_and_diagnostics(hass, aioclient_mock) -> None:
    mock_operator(aioclient_mock)
    entry = toei_entry()
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.data[DOMAIN]["odpt:toei"] is entry.runtime_data
    state = hass.states.get("sensor.toei_subway_kasuga_next_departure")
    assert state.attributes["attribution"] == TOEI_CREDIT
    assert state.attributes["provider"] == "odpt"
    assert [d["line"] for d in state.attributes["departures"]] == ["Mita Line"]
    # The key of an entry that has one is hidden from the diagnostics, and never sent to the public server.
    diagnostics = json.dumps(await async_get_config_entry_diagnostics(hass, entry), default=str)
    assert KEY not in diagnostics
    assert all(not url.query for url in requested(aioclient_mock))


# ── Setup ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _start(hass, **extra):
    """The first step done, then the menu: the departures at a station (the journeys have their own tests)."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"provider": "odpt", **extra})
    # The networks of ODPT combine into journeys: the menu asks what to follow.
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "scope")
    assert result["menu_options"] == ["station", "journey", "network_entry"]
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "station"})


async def _finish(hass, result):
    """Wait for the download behind its progress step, when there is one."""
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def test_toei_flow(hass, aioclient_mock) -> None:
    mock_operator(aioclient_mock)
    result = await _start(hass)
    # Straight to the list of operators: no search, no request.
    assert result["step_id"] == "operator"
    assert aioclient_mock.call_count == 0
    options = result["data_schema"].schema["network"].config["options"]
    assert [(o["value"], o["label"]) for o in options] == [
        ("toei", "Toei Subway — Tokyo"),
        ("tokyo-metro", "Tokyo Metro — Tokyo (API key)"),
        ("mir", "Tsukuba Express — Tokyo, Ibaraki (API key)"),
        ("twr", "Rinkai Line — Tokyo (API key)"),
        ("tama-monorail", "Tama Monorail — Tokyo (API key)"),
        ("yokohama-subway", "Yokohama Municipal Subway — Yokohama (API key)"),
        ("kyoto-subway", "Kyoto City Subway — Kyoto (API key)"),
    ]

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "toei"})
    result = await _finish(hass, result)
    assert result["step_id"] == "search"
    assert result["description_placeholders"] == {"network": "Toei Subway"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"query": "kasuga"})
    labels = {o["value"]: o["label"] for o in result["data_schema"].schema["stop"].config["options"]}
    assert labels == {
        "metro:K1": "Kasuga · Metro · Mita Line · → Nishi-Takashimadaira",
        "metro:K2": "Kasuga · Metro · Mita Line · → 目黒",
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"stop": "metro:K1"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"lines": ["R1"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Toei Subway Kasuga"
    assert result["result"].unique_id == "odpt:toei_metro:K1"
    assert result["data"]["provider"] == "odpt"
    assert result["data"]["network"] == TOEI.as_dict()
    assert "api_key" not in result["data"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.toei_subway_kasuga_next_departure")
    assert state.attributes["attribution"] == TOEI_CREDIT
    # The timetable was downloaded once, for the flow and the coordinator.
    assert len([u for u in requested(aioclient_mock) if str(u) == TOEI.gtfs_url]) == 1


async def test_operator_with_a_key_needs_it(hass, aioclient_mock) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "tokyo-metro"})
    assert result["step_id"] == "user"
    assert result["errors"] == {"api_key": "api_key_required"}
    # ODPT stays chosen.
    assert result["data_schema"]({})["provider"] == "odpt"
    assert aioclient_mock.call_count == 0
    # With a key, the timetable is asked for, the key in its address.
    mock_operator(aioclient_mock, METRO)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"provider": "odpt", "api_key": KEY})
    assert result["step_id"] == "operator"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "tokyo-metro"})
    result = await _finish(hass, result)
    assert result["step_id"] == "search"
    assert [u.query[KEY_PARAM] for u in requested(aioclient_mock)] == [KEY]


async def test_key_refused_goes_back_to_the_first_step(hass, aioclient_mock) -> None:
    aioclient_mock.get(METRO.gtfs_url, status=403)
    result = await _start(hass, api_key=KEY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "tokyo-metro"})
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_auth"}
    assert result["data_schema"]({})["provider"] == "odpt"


async def test_key_refused_before_any_progress(hass, aioclient_mock, monkeypatch) -> None:
    """A download that fails at once (no progress step was shown) goes back to the first step too."""

    async def refused(self) -> None:
        raise ProviderAuthError("refused")

    monkeypatch.setattr(OdptProvider, "prepare", refused)
    result = await _start(hass, api_key=KEY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "tokyo-metro"})
    assert result["type"] is FlowResultType.FORM
    assert (result["step_id"], result["errors"]) == ("user", {"base": "invalid_auth"})

    async def broken(self) -> None:
        raise ProviderError("down")

    monkeypatch.setattr(OdptProvider, "prepare", broken)
    result = await _start(hass, api_key=KEY)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "tokyo-metro"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "cannot_connect")


async def test_download_fails_for_another_reason(hass, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, status=500)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"network": "toei"})
    result = await _finish(hass, result)
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "cannot_connect")
