"""The fallback zip: a timetable made on a PC from pages read there, used when the pages read by Home Assistant do not
give one (a site that refuses). Seibu stands for every company read page by page; its pages are invented
(`tests/seibu_pages.py`)."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import logging
import time
import zipfile
from pathlib import Path

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.public_transport import journeys
from custom_components.public_transport.providers import (
    ProviderRateLimitError,
    create_provider,
    station_pages,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.seibu import LINES, NETWORK, SeibuProvider
from custom_components.public_transport.providers.station_pages import Page, PageData, StationPagesProvider, _Store

from .seibu_pages import Site, mock_site, trains

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("build_fallback", ROOT / "scripts" / "build_fallback.py")
assert SPEC is not None and SPEC.loader is not None
build_fallback = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_fallback)

REVISION = "2025-03-15"
# The trains the site shows, and those of the fallback (another number, to tell them apart).
SITE_TRAINS = ["9001", "9031"]
FALLBACK_TRAINS = ["7001", "7031"]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    """Each test reads into its own folder, with no delay between two requests, and nothing kept in memory."""
    monkeypatch.setattr(StationPagesProvider, "request_interval", 0.0)
    caches = (
        gtfs_module._STATIC,
        gtfs_module._LOCKS,
        journeys._NETWORKS,
        journeys._WALKS,
        station_pages._STORES,
        station_pages._SITES,
        station_pages._FAILED,
        station_pages._FALLBACKS,
    )
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def provider_for(hass, folder: Path) -> SeibuProvider:
    return create_provider(
        "seibu",
        async_get_clientsession(hass),
        None,
        network=NETWORK.as_dict(),
        cache_dir=folder,
        executor=hass.async_add_executor_job,
        language="en",
    )


def write_pages(folder: Path, site: Site, now: float) -> Path:
    """The page files a PC keeps: what `_Store` writes, one file for each page of the site."""
    store = _Store(folder)
    for page, rows in site.rows.items():
        store.write(page, PageData(now, REVISION, rows))
    return folder


async def make_fallback(tmp_path: Path, number: str = "7001", *, now: float | None = None) -> None:
    """The fallback zip of two invented trains in the cache folder, made by the script as on a PC."""
    now = time.time() if now is None else now
    pages = write_pages(tmp_path / "pc" / "pages", Site().add(*trains(10, number)), now)
    argv = ["seibu", "--pages", str(pages), "--out", str(tmp_path)]
    await asyncio.to_thread(build_fallback.main, argv, now)


def refuse_everything(aioclient_mock) -> None:
    """The site answers 403 to every page."""
    overrides = {
        Page(stop.code, digit): {"status": 403}
        for line in LINES
        for stop in line.stops
        for digit in (stop.up, stop.down)
        if digit
    }
    mock_site(aioclient_mock, None, overrides)


async def stop_of(provider: SeibuProvider):
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    return stop


async def numbers(provider: SeibuProvider, stop) -> list[str]:
    return [d.train_number for d in (await provider.departures([stop]))[stop.key]]


def fallback_files(tmp_path: Path) -> dict[str, bytes]:
    """The fallback's two files (the parsed copy `seibu.fallback.cache.json` next to them is the integration's own)."""
    return {
        path.name: path.read_bytes() for path in sorted(tmp_path.glob("seibu.fallback.*")) if "cache" not in path.name
    }


# ── Home Assistant's side ───────────────────────────────────────────────────────────────────────────────────────────
async def test_without_a_fallback_nothing_changes(hass, aioclient_mock, tmp_path) -> None:
    """No fallback file: the pages are read and used as before, and no file of the kind appears."""
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    stop = await stop_of(provider)
    assert await numbers(provider, stop) == SITE_TRAINS
    assert provider.timetable_source == "pages" and provider.fallback_details == {}
    assert fallback_files(tmp_path) == {}


async def test_a_refusing_site_gives_the_fallback_which_is_never_written(hass, aioclient_mock, tmp_path) -> None:
    """403 with no page read: the departures are the fallback's, no error, and its files are left as they were."""
    await make_fallback(tmp_path)
    before = fallback_files(tmp_path)
    assert set(before) == {"seibu.fallback.zip", "seibu.fallback.json"}
    refuse_everything(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    stop = await stop_of(provider)
    assert await numbers(provider, stop) == FALLBACK_TRAINS
    assert provider.timetable_source == "fallback"
    assert provider.fallback_details["revision"] == REVISION and provider.fallback_details["built"]
    # Asked again, and after a restart: the same, and the files are byte for byte what they were.
    assert await numbers(provider, stop) == FALLBACK_TRAINS
    for cache in (station_pages._STORES, gtfs_module._STATIC):
        cache.clear()
    restarted = provider_for(hass, tmp_path)
    assert await numbers(restarted, await stop_of(restarted)) == FALLBACK_TRAINS
    assert fallback_files(tmp_path) == before


async def test_the_pages_read_are_used_when_they_are_enough(hass, aioclient_mock, tmp_path) -> None:
    """Every needed page usable: the own zip, though a fallback is there."""
    await make_fallback(tmp_path)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    stop = await stop_of(provider)
    assert await numbers(provider, stop) == SITE_TRAINS
    assert provider.timetable_source == "pages"
    # The site refuses later: the pages read stay enough, the own zip is still the one.
    refuse_everything(aioclient_mock)
    assert await numbers(provider, stop) == SITE_TRAINS
    assert provider.timetable_source == "pages"


async def test_the_whole_network_half_read_gives_the_fallback_then_the_pages(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    """With the whole network on, the pages are enough only when at most 2 % of the network is missing."""
    await make_fallback(tmp_path)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    provider.whole_network = True
    stop = await stop_of(provider)
    network = len(provider._network_pages({}))
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", network // 2 - 2)
    assert await numbers(provider, stop) == FALLBACK_TRAINS
    assert provider.timetable_source == "fallback"
    # The rest is read: the own zip is the one again.
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", network)
    assert await numbers(provider, stop) == SITE_TRAINS
    assert provider.timetable_source == "pages"


@pytest.mark.parametrize("fault", ["url", "not a zip", "no description"])
async def test_a_fallback_that_does_not_fit_is_ignored_with_one_warning(
    hass, aioclient_mock, tmp_path, caplog, fault
) -> None:
    """Another feed's address, or no GTFS zip at all: left alone, told once, the own zip (or the error) as before."""
    await make_fallback(tmp_path)
    meta_path, zip_path = tmp_path / "seibu.fallback.json", tmp_path / "seibu.fallback.zip"
    if fault == "url":
        meta_path.write_text(json.dumps({**json.loads(meta_path.read_text()), "url": "https://elsewhere/gtfs.zip"}))
    elif fault == "not a zip":
        zip_path.write_bytes(b"this is not a zip")
    else:
        meta_path.unlink()
    before = fallback_files(tmp_path)
    refuse_everything(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    stop = await stop_of(provider)
    with caplog.at_level(logging.WARNING):
        # No page could be read, the zip made here holds the lines and no train.
        assert await numbers(provider, stop) == []
        assert await numbers(provider, stop) == []
    assert provider.timetable_source == "pages"
    assert caplog.text.count("fallback zip") == 1
    assert fallback_files(tmp_path) == before


async def test_a_fallback_made_another_way_is_still_used(hass, aioclient_mock, tmp_path, caplog) -> None:
    """A fallback of another `build` is better than nothing: used, told at debug level."""
    await make_fallback(tmp_path)
    meta_path = tmp_path / "seibu.fallback.json"
    meta_path.write_text(json.dumps({**json.loads(meta_path.read_text()), "build": 99}))
    refuse_everything(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    stop = await stop_of(provider)
    with caplog.at_level(logging.DEBUG):
        assert await numbers(provider, stop) == FALLBACK_TRAINS
    assert "made another way" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING and "fallback zip" in r.getMessage()]


async def test_read_pages_does_not_raise_with_a_fallback(hass, aioclient_mock, tmp_path) -> None:
    """The config flow reads the pages of a journey: a refusal is not an error when a fallback can serve."""
    refuse_everything(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    await stop_of(provider)
    with pytest.raises(ProviderRateLimitError):
        await provider.read_pages()
    await make_fallback(tmp_path)
    other = provider_for(hass, tmp_path)
    await stop_of(other)
    await other.read_pages()


# ── The script ──────────────────────────────────────────────────────────────────────────────────────────────────────
def csv_of(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in ("trips.txt", "stop_times.txt", "stops.txt")}


async def test_the_script_makes_the_zip_home_assistant_makes(tmp_path) -> None:
    """The same trips, stop times and stops as `_write_zip` from the same pages on the same day, and its description."""
    now = time.time()
    pages = write_pages(tmp_path / "pages", Site().add(*trains(10), *trains(40, "8001", 1)), now)
    out = tmp_path / "out"
    await asyncio.to_thread(build_fallback.main, ["seibu", "--pages", str(pages), "--out", str(out)], now)
    assert sorted(path.name for path in out.iterdir()) == ["seibu.fallback.json", "seibu.fallback.zip"]
    made = tmp_path / "ha" / "seibu.zip"
    store = _Store(pages)
    store.load()
    reference = build_fallback.make_provider("seibu", tmp_path / "ha", None)
    reference._write_zip(made, store, now)
    assert csv_of((out / "seibu.fallback.zip").read_bytes()) == csv_of(made.read_bytes())
    assert csv_of(made.read_bytes())["trips.txt"].count(b"\n") > 2
    meta = json.loads((out / "seibu.fallback.json").read_text())
    assert meta == {
        "provider": "seibu",
        "url": NETWORK.gtfs_url,
        "build": SeibuProvider.build_version,
        "built": now,
        "pages": len(store.pages),
        "revision": REVISION,
    }


def run_script(argv: list[str]) -> str | None:
    """What the script says when it stops (its exit message), None when it made the zip."""
    try:
        build_fallback.main(argv)
    except SystemExit as stop:
        return str(stop.code)
    return None


async def test_the_script_refuses_what_it_cannot_make(tmp_path) -> None:
    """An empty folder of pages, or a provider that is not read from pages, stops it with a message and no file."""
    (tmp_path / "pages").mkdir()
    where = ["--pages", str(tmp_path / "pages"), "--out", str(tmp_path / "out")]
    assert "no usable page" in await asyncio.to_thread(run_script, ["seibu", *where])
    assert "not a company read from pages" in await asyncio.to_thread(run_script, ["star", *where])
    assert not (tmp_path / "out").exists()
