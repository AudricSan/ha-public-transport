"""The alert sources an entry chooses: Ekispert, NAVITIME, the notifications of the phone, the watch window, and the
rules they share (a key never shown, a source down that keeps its alerts, one request for all the entries)."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from types import SimpleNamespace

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.public_transport.alerts import ekispert, navitime
from custom_components.public_transport.alerts.common import closes, watching
from custom_components.public_transport.alerts.config import AlertConfig
from custom_components.public_transport.alerts.hub import HUB_KEY, get_hub
from custom_components.public_transport.alerts.phone import PhoneWatcher, parse_rules
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics

from . import star_data as data
from .test_init import make_entry, setup

KEY = "EKI/secret+key=1"
INFO = ekispert.INFORMATION_URL
BINARY = "binary_sensor.star_republique_traffic_alert"
SENSOR = "sensor.star_republique_next_departure"
MINUTE = timedelta(minutes=1)


def item(code: str, name: str, title: str = "遅延", status: str = "列車遅延", **more) -> dict:
    return {
        "provider": "rescuenow",
        "status": status,
        "Line": {"code": code, "Name": name},
        "Title": title,
        "Comment": [{"text": "short text", "status": "short"}, {"text": "long text", "status": "long"}],
        "Datetime": "2026-12-23T10:00:00+09:00",
        **more,
    }


def answer(*items: dict) -> dict:
    return {"ResultSet": {"Information": list(items)}}


def eki_entry(hass, stop_id="1201", lines=("65",), *, key=KEY, **options):
    return make_entry(
        hass,
        stop_id=stop_id,
        lines=("0004", "0011") if stop_id == "1201" else ("0011",),
        alert_sources=["ekispert"],
        ekispert_key=key,
        ekispert_lines=list(lines),
        **options,
    )


def calls(aioclient_mock, url: str) -> list:
    return data.calls_to(aioclient_mock, url)


async def setup_together(hass, aioclient_mock, *entries) -> None:
    """The entries set up during Home Assistant's start, as they are after a restart: the sources are first read
    once it runs, with every entry there."""
    hass.set_state(CoreState.not_running)
    data.mock_network(aioclient_mock)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(entries[0].entry_id)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture(autouse=True)
def clock(freezer):
    """The clock the tests move forward: the sources compare times, which the timers' own time does not carry."""
    CLOCK.append(freezer)
    yield freezer
    CLOCK.clear()


CLOCK: list = []


async def later(hass, minutes: float) -> None:
    """`minutes` further on: the clock moves, and the timers due fire."""
    CLOCK[0].tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def alert_titles(hass, entity: str = BINARY) -> list[str]:
    return [a["title"] for a in hass.states.get(entity).attributes["alerts"]]


# ── What the answers may look like ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "shape",
    [
        None,
        "",
        [],
        {},
        {"ResultSet": None},
        {"ResultSet": {}},
        {"ResultSet": {"Information": None}},
        {"ResultSet": {"Information": ""}},
        {"ResultSet": {"Information": []}},
        {"ResultSet": {"Information": {}}},
        {"ResultSet": [1]},
        {"ResultSet": {"Information": ["text", 3, None]}},
    ],
)
def test_ekispert_answers_with_nothing_in_them(shape) -> None:
    assert ekispert.parse_information(shape) == []


def test_ekispert_one_information_as_an_object_or_in_an_array() -> None:
    one = item("65", "Yamanote")
    as_object = ekispert.parse_information({"ResultSet": {"Information": one}})
    as_array = ekispert.parse_information({"ResultSet": {"Information": [one]}})
    assert as_object == as_array
    code, alert = as_object[0]
    assert code == "65"
    assert alert.title == "Yamanote: 遅延"
    assert alert.description == "long text"
    assert alert.level == 2
    assert alert.source == "Ekispert"
    assert alert.start == datetime.fromisoformat("2026-12-23T01:00:00+00:00")


def test_ekispert_lists_may_be_objects_texts_or_missing_inside() -> None:
    odd = {
        "status": "運転見合わせ",
        "Line": [{"code": "1", "Name": "A"}, {"code": "2", "Name": "B"}],
        "Title": "t",
        "Comment": {"text": "only", "status": "short"},
        "Section": {"Point": {"Station": {"Name": "X"}, "Prefecture": "p"}},
    }
    found = ekispert.parse_information({"ResultSet": {"Information": odd}})
    assert [code for code, _ in found] == ["1", "2"]
    assert found[0][1].level == 3
    assert found[0][1].description == "only (X)"
    # A text comment, sections as a list of points, a missing line (no code: nothing to attach it to).
    plain = {"status": "s", "Line": {"code": "3"}, "Comment": "plain", "Section": [{"Point": [{"Station": "X"}, "Y"]}]}
    code, alert = ekispert.parse_information({"ResultSet": {"Information": [plain, {"status": "s"}]}})[0]
    assert (code, alert.description, alert.title) == ("3", "plain (X - Y)", "s")


def test_a_return_to_normal_closes_the_alert() -> None:
    notice = item("65", "A", title="平常運転", status="平常運転")
    assert ekispert.parse_information(answer(notice)) == []
    assert closes("遅延 後 運転再開") and closes("平常") and not closes("遅延")


def test_navitime_keeps_the_last_announcement_of_a_thread() -> None:
    def post(thread, when, status, summary, condition="遅延"):
        return {
            "thread_id": thread,
            "date": when,
            "status": status,
            "summary": summary,
            "detail": "d",
            "condition": condition,
        }

    items = [
        post("t1", "2026-12-23T10:30:00+09:00", "続報", "newer"),
        post("t1", "2026-12-23T10:00:00+09:00", "新規", "older"),
        post("t2", "2026-12-23T09:00:00+09:00", "新規", "closed soon"),
        post("t2", "2026-12-23T11:00:00+09:00", "続報", "back", "平常運転"),
        {"summary": "no thread"},
        "text",
    ]
    for shape in ({"items": items}, {"items": None}, {}, []):
        found = navitime.parse_items(shape)
        assert [a.title for a in found] == (["newer"] if shape == {"items": items} else [])
    # One item as an object is read too.
    assert [a.id for a in navitime.parse_items({"items": items[0]})] == ["navitime:t1"]


def test_navitime_contract_is_checked() -> None:
    assert navitime.valid_contract("api.example.co.jp", "cid_1", ["00000769.1"])
    for host in ("https://api.example.jp", "api.example.jp/x", "user@api.example.jp", "localhost", "a b.jp", ""):
        assert not navitime.valid_contract(host, "cid", ["l"])
    assert not navitime.valid_contract("api.example.jp", "c/d", ["l"])
    assert not navitime.valid_contract("api.example.jp", "cid", [])
    assert not navitime.valid_contract("api.example.jp", "cid", ["a?b=c"])


# ── The choice of an entry ───────────────────────────────────────────────────────────────────────────────────────
def test_an_option_that_is_absent_is_the_network_and_an_empty_one_is_none() -> None:
    assert AlertConfig.from_options({}).sources == ("network",)
    assert AlertConfig.from_options({"alert_sources": None}).network
    assert AlertConfig.from_options({"alert_sources": []}).sources == ()
    assert not AlertConfig.from_options({"alert_sources": []}).network
    config = AlertConfig.from_options(
        {"alert_sources": ["ekispert"], "alert_interval": 1, "ekispert_lines": ["1:2", "3"]}
    )
    assert (config.interval, config.ekispert_lines, config.ekispert) == (5, ("1", "2", "3"), False)


async def test_an_entry_made_before_the_option_keeps_the_network_alerts(hass, aioclient_mock) -> None:
    entry = make_entry(hass)
    assert "alert_sources" not in entry.options
    await setup(hass, aioclient_mock, entry)
    assert hass.states.get(BINARY).state == "on"
    alert = hass.states.get(BINARY).attributes["alerts"][0]
    assert alert["id"] == "P1"
    assert alert["source"] == "STAR"
    assert HUB_KEY not in hass.data or not get_hub(hass)._regs


async def test_none_gives_no_alert_and_the_departures_stay(hass, aioclient_mock) -> None:
    entry = make_entry(hass, alert_sources=[])
    await setup(hass, aioclient_mock, entry)
    assert hass.states.get(BINARY).state == "off"
    assert hass.states.get(BINARY).attributes["alerts"] == []
    assert hass.states.get(SENSOR).attributes["alerts"] == []
    assert len(hass.states.get(SENSOR).attributes["departures"]) == 3


# ── Ekispert ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_ekispert_alerts_are_united_with_the_network_ones(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = make_entry(
        hass, alert_sources=["network", "ekispert"], ekispert_key=KEY, ekispert_lines=["65"], lines=("0004",)
    )
    await setup(hass, aioclient_mock, entry)
    state = hass.states.get(BINARY)
    assert state.state == "on"
    by_source = {a["source"]: a for a in state.attributes["alerts"]}
    assert set(by_source) == {"STAR", "Ekispert"}
    assert by_source["Ekispert"]["title"] == "Yamanote: 遅延"
    assert by_source["Ekispert"]["stale"] is False
    request = calls(aioclient_mock, INFO)
    assert len(request) == 1
    assert request[0][1].query == {"key": KEY, "operationLineCode": "65"}
    # The line sensor takes only the alerts of its own line.
    assert hass.states.get("sensor.star_republique_line_c4").attributes["alerts"][0]["source"] == "STAR"


async def test_ekispert_alone_replaces_the_network_alerts(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer())
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    # Nothing received: off, never « normal » (the network's alert P1 is not asked for).
    assert hass.states.get(BINARY).state == "off"
    assert hass.states.get(BINARY).attributes["alerts"] == []
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    status = diagnostics["alert_sources"]["status"]["ekispert"]
    assert (status["error"], status["alerts"]) == (None, 0)


async def test_one_request_serves_every_entry_with_the_key(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote"), item("66", "Chuo")))
    first = eki_entry(hass, "1201", ["65"])
    second = eki_entry(hass, "1301", ["66", "67"])
    third = eki_entry(hass, "8000", ["66"], key="another key")
    await setup_together(hass, aioclient_mock, first, second, third)
    requests = calls(aioclient_mock, INFO)
    # Two keys, two requests; the first key carries the lines of both entries, once.
    assert sorted(r[1].query["key"] for r in requests) == sorted([KEY, "another key"])
    shared = next(r for r in requests if r[1].query["key"] == KEY)
    assert shared[1].query["operationLineCode"] == "65:66:67"
    assert alert_titles(hass, BINARY) == ["Yamanote: 遅延"]
    assert alert_titles(hass, "binary_sensor.star_gares_traffic_alert") == ["Chuo: 遅延"]
    # Every interval (30 minutes), again once for the key.
    await later(hass, 10)
    assert len(calls(aioclient_mock, INFO)) == 2
    await later(hass, 21)
    assert len(calls(aioclient_mock, INFO)) == 4


async def test_the_interval_is_the_shortest_and_never_under_five_minutes(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer())
    entry = eki_entry(hass, alert_interval=1)
    await setup(hass, aioclient_mock, entry)
    assert len(calls(aioclient_mock, INFO)) == 1
    await later(hass, 3)
    assert len(calls(aioclient_mock, INFO)) == 1
    await later(hass, 3)
    assert len(calls(aioclient_mock, INFO)) == 2


async def test_nothing_is_asked_during_a_pause(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = eki_entry(hass, pause={"days": list("1234567")})
    await setup(hass, aioclient_mock, entry)
    await later(hass, 40)
    assert calls(aioclient_mock, INFO) == []
    # The pause over, the next tick asks at once.
    entry.runtime_data.set_pause(entry.entry_id, {})
    hass.config_entries.async_update_entry(entry, options={**entry.options, "pause": {}})
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, 1)
    assert len(calls(aioclient_mock, INFO)) >= 1


async def test_a_source_down_keeps_its_alerts_marked_stale_without_hurting_the_departures(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    assert alert_titles(hass) == ["Yamanote: 遅延"]
    aioclient_mock.clear_requests()
    # 31 minutes on, the network's own update (its timer) answers with times of that moment.
    CLOCK[0].tick(timedelta(minutes=31))
    data.mock_network(aioclient_mock)
    aioclient_mock.get(INFO, status=500)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(BINARY)
    assert state.state == "on"
    assert [(a["title"], a["stale"]) for a in state.attributes["alerts"]] == [("Yamanote: 遅延", True)]
    departures = hass.states.get(SENSOR)
    assert departures.state != "unavailable"
    assert (departures.attributes["stale"], departures.attributes["last_error"]) == (False, None)
    assert len(departures.attributes["departures"]) == 3
    status = (await async_get_config_entry_diagnostics(hass, entry))["alert_sources"]["status"]["ekispert"]
    assert "HTTP 500" in status["error"]
    # Back up: fresh again, the error gone.
    aioclient_mock.clear_requests()
    data.mock_network(aioclient_mock)
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote", title="again")))
    await later(hass, 31)
    assert [(a["title"], a["stale"]) for a in hass.states.get(BINARY).attributes["alerts"]] == [
        ("Yamanote: again", False)
    ]


async def test_a_403_says_the_alert_function_needs_a_paid_key(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, status=403)
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    error = (await async_get_config_entry_diagnostics(hass, entry))["alert_sources"]["status"]["ekispert"]["error"]
    assert "403" in error and "rescuenow" in error and "paid key" in error and "free" in error
    assert KEY not in error


async def test_the_key_is_never_shown(hass, aioclient_mock, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    url_with_key = f"{INFO}?key={KEY}&operationLineCode=65"
    aioclient_mock.get(INFO, exc=aiohttp.ClientError(f"Cannot connect to host {url_with_key} ssl:default"))
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    await later(hass, 31)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["options"]["ekispert_key"] == "**REDACTED**"
    status = diagnostics["alert_sources"]["status"]["ekispert"]
    assert status["error"] == "Ekispert: cannot be reached (ClientError)"
    dumped = json.dumps(diagnostics, default=str)
    for form in (KEY, "EKI%2Fsecret%2Bkey%3D1", "EKI/secret+key=1"):
        assert form not in dumped
        assert form not in caplog.text
        assert form not in json.dumps({e: dict(hass.states.get(e).attributes) for e in (BINARY, SENSOR)}, default=str)
    assert "api.ekispert.jp" not in dumped


async def test_a_failure_nobody_planned_is_logged_without_its_text(hass, aioclient_mock, caplog, monkeypatch) -> None:
    async def boom(*_args):
        raise RuntimeError(f"secret {KEY}")

    monkeypatch.setattr("custom_components.public_transport.alerts.hub.fetch_information", boom)
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    status = (await async_get_config_entry_diagnostics(hass, entry))["alert_sources"]["status"]["ekispert"]
    assert status["error"] == "Ekispert: unexpected error, see the log"
    assert KEY not in caplog.text
    assert hass.states.get(SENSOR).state != "unavailable"


# ── What closes an alert, and what does not ──────────────────────────────────────────────────────────────────────
STOPPED = "運転見合わせ、運転再開見込みは12時頃"


def test_a_resumption_that_is_expected_does_not_close_an_alert() -> None:
    assert not closes(STOPPED) and not closes("平常運転に戻るまで") and not closes("運転再開予定")
    assert closes("運転を再開しました 運転再開") and closes("平常運転に戻りました")


def test_ekispert_closes_on_the_status_alone() -> None:
    stopped = item("65", "A", title=STOPPED, status="運転見合わせ")
    assert [alert.title for _, alert in ekispert.parse_information(answer(stopped))] == [f"A: {STOPPED}"]
    assert ekispert.parse_information(answer(item("65", "A", title="x", status="平常運転"))) == []
    # The word in a title does not close it: only the status does.
    assert len(ekispert.parse_information(answer(item("65", "A", title="平常運転に戻るまで", status="列車遅延")))) == 1


def test_navitime_closes_on_the_condition_alone() -> None:
    def thread(summary: str, condition: str) -> dict:
        return {
            "items": [
                {"thread_id": "t", "date": "2026-12-23T10:00:00+09:00", "summary": summary, "condition": condition}
            ]
        }

    assert len(navitime.parse_items(thread(STOPPED, "運転見合わせ"))) == 1
    assert len(navitime.parse_items(thread("平常運転に戻るまで", "遅延"))) == 1
    assert navitime.parse_items(thread("back", "平常運転")) == []


# ── No call for what a reload or a second entry already has ─────────────────────────────────────────────────────
async def test_saving_the_options_of_an_entry_costs_no_new_call(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = eki_entry(hass)
    await setup(hass, aioclient_mock, entry)
    assert len(calls(aioclient_mock, INFO)) == 1
    hass.config_entries.async_update_entry(entry, options={**entry.options, "max_departures": 3})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.data is not None
    # Reloaded, within the interval: the alerts come from the answer already read.
    assert len(calls(aioclient_mock, INFO)) == 1
    assert alert_titles(hass) == ["Yamanote: 遅延"]
    # A second entry asking for the same lines costs none; one asking for another line costs one.
    second = eki_entry(hass, "1301", ["65"])
    await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls(aioclient_mock, INFO)) == 1
    third = eki_entry(hass, "8000", ["66"])
    await hass.config_entries.async_setup(third.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls(aioclient_mock, INFO)) == 2
    assert calls(aioclient_mock, INFO)[1][1].query["operationLineCode"] == "65:66"


async def test_a_source_that_fails_is_not_asked_again_for_a_new_line_before_its_interval(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, status=500)
    first = eki_entry(hass, "1201", ["65"])
    await setup(hass, aioclient_mock, first)
    second = eki_entry(hass, "1301", ["66"])
    await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, 3)
    assert len(calls(aioclient_mock, INFO)) == 1


async def test_alerts_whose_line_code_is_none_asked_for_go_to_the_entries_of_the_key(hass, aioclient_mock) -> None:
    """The answer is filtered by the request: should its codes not be those of the request, the alerts are not lost."""
    aioclient_mock.get(INFO, json=answer(item("A-1", "Yamanote")))
    first, second = eki_entry(hass, "1201", ["65"]), eki_entry(hass, "1301", ["66"])
    await setup_together(hass, aioclient_mock, first, second)
    assert alert_titles(hass) == ["Yamanote: 遅延"]
    assert alert_titles(hass, "binary_sensor.star_gares_traffic_alert") == ["Yamanote: 遅延"]


# ── NAVITIME ─────────────────────────────────────────────────────────────────────────────────────────────────────
HOST, CID = "api.navi.example.jp", "client-9"
NAVI = f"https://{HOST}/{CID}/v1/operation_train/link"


def navi_entry(hass, stop_id="1201", links=("00000769.1",), **options):
    return make_entry(
        hass,
        stop_id=stop_id,
        lines=("0004", "0011") if stop_id == "1201" else ("0011",),
        alert_sources=["navitime"],
        navitime_host=HOST,
        navitime_cid=CID,
        navitime_links=list(links),
        **options,
    )


def thread(identifier: str, summary: str, when: str, condition: str = "遅延") -> dict:
    return {"thread_id": identifier, "date": when, "summary": summary, "condition": condition, "detail": "more"}


async def test_navitime_requests_each_link_once_for_all_the_entries(hass, aioclient_mock, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    aioclient_mock.get(
        NAVI,
        json={
            "items": [
                thread("t1", "stopped", "2026-12-23T10:00:00+09:00"),
                thread("t1", "back", "2026-12-23T11:00:00+09:00", "平常運転"),
                thread("t2", "delayed", "2026-12-23T10:00:00+09:00"),
            ]
        },
    )
    first = navi_entry(hass, "1201", ["L1", "L2"])
    second = navi_entry(hass, "1301", ["L2"])
    await setup_together(hass, aioclient_mock, first, second)
    requests = calls(aioclient_mock, NAVI)
    assert sorted(r[1].query["link"] for r in requests) == ["L1", "L2"]
    assert alert_titles(hass) == ["delayed"]
    assert hass.states.get(BINARY).attributes["alerts"][0]["source"] == "NAVITIME"
    assert CID not in caplog.text
    assert CID not in json.dumps(await async_get_config_entry_diagnostics(hass, first), default=str)


async def test_navitime_403_explains_the_ip_access(hass, aioclient_mock) -> None:
    aioclient_mock.get(NAVI, status=403)
    entry = navi_entry(hass)
    await setup(hass, aioclient_mock, entry)
    error = (await async_get_config_entry_diagnostics(hass, entry))["alert_sources"]["status"]["navitime"]["error"]
    assert "IP address" in error and CID not in error


# ── The notifications of the phone ───────────────────────────────────────────────────────────────────────────────
PHONE = "sensor.phone_last_notification"
APP = "jp.co.example.trafficapp"


def phone_entry(hass, **options):
    return make_entry(
        hass,
        alert_sources=["phone"],
        phone_entity=PHONE,
        phone_apps=[APP],
        phone_words="C4 = C4線, 遅延\n11",
        **options,
    )


def notify(hass, package: str, title: str, text: str, post: int, *, ago: float = 0) -> None:
    """A notification of the sensor (it exists before: a sensor that appears holds yesterday's, which is no news);
    `post_time` is in milliseconds since the epoch, `ago` minutes before now, `post` tells two apart."""
    if hass.states.get(PHONE) is None:
        hass.states.async_set(PHONE, "unknown")
    posted = int((dt_util.utcnow() - timedelta(minutes=ago)).timestamp() * 1000) + post
    hass.states.async_set(
        PHONE, text, {"package": package, "android.title": title, "android.text": text, "post_time": posted}
    )


def test_the_rules_are_read_from_lines() -> None:
    rules = parse_rules("C4 = C4線, 遅延、運休\n  \n11\n= nothing")
    assert [(r.name, r.words) for r in rules] == [("C4", ("C4線", "遅延", "運休")), ("11", ("11",))]


async def test_a_notification_of_a_chosen_app_raises_an_alert_and_a_notice_of_return_closes_it(
    hass, aioclient_mock
) -> None:
    entry = phone_entry(hass)
    await setup(hass, aioclient_mock, entry)
    assert hass.states.get(BINARY).state == "off"
    notify(hass, APP, "C4線", "遅延しています", 1)
    await hass.async_block_till_done()
    state = hass.states.get(BINARY)
    assert state.state == "on"
    alert = state.attributes["alerts"][0]
    assert (alert["title"], alert["source"], alert["lines"]) == ("C4", "Phone notification", ["C4"])
    assert alert["description"] == "遅延しています"
    # The same notification again (same post time) changes nothing; the line's own sensor shows it too.
    notify(hass, APP, "C4線", "遅延しています", 1)
    await hass.async_block_till_done()
    assert len(hass.states.get(BINARY).attributes["alerts"]) == 1
    assert hass.states.get("sensor.star_republique_line_c4").attributes["alerts"][0]["source"] == "Phone notification"
    # Back to normal.
    notify(hass, APP, "C4線", "平常運転に戻りました", 2)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "off"
    status = (await async_get_config_entry_diagnostics(hass, entry))["alert_sources"]["status"]["phone"]
    assert status["alerts"] == 0


async def test_an_alert_lasts_two_hours_then_goes(hass, aioclient_mock) -> None:
    entry = phone_entry(hass)
    await setup(hass, aioclient_mock, entry)
    notify(hass, APP, "11", "11 は運休", 1)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "on"
    await later(hass, 119)
    assert hass.states.get(BINARY).state == "on"
    await later(hass, 2)
    assert hass.states.get(BINARY).state == "off"


async def test_the_duration_can_be_changed(hass, aioclient_mock) -> None:
    entry = phone_entry(hass, phone_duration=10)
    await setup(hass, aioclient_mock, entry)
    notify(hass, APP, "11", "11 は運休", 1)
    await hass.async_block_till_done()
    await later(hass, 11)
    assert hass.states.get(BINARY).state == "off"


async def test_a_notification_of_another_app_is_never_read_or_logged(hass, aioclient_mock, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    entry = phone_entry(hass)
    await setup(hass, aioclient_mock, entry)
    private = "my private message 遅延 C4線"
    notify(hass, "com.other.chat", "Friend", private, 1)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "off"
    assert private not in caplog.text and "Friend" not in caplog.text
    assert private not in json.dumps(await async_get_config_entry_diagnostics(hass, entry), default=str)


async def test_only_the_package_of_a_notification_is_read_before_the_app_is_known(hass) -> None:
    read: list[str] = []

    class Spy(Mapping):
        def __getitem__(self, key):
            read.append(key)
            return {"package": "com.other.chat"}[key]

        def get(self, key, default=None):
            read.append(key)
            return {"package": "com.other.chat"}.get(key, default)

        def __iter__(self):
            read.append("<iter>")
            return iter(["package"])

        def __len__(self):
            read.append("<len>")
            return 1

    changed = []
    watcher = PhoneWatcher(
        hass, PHONE, frozenset({APP}), parse_rules("C4"), timedelta(hours=2), lambda: changed.append(1)
    )
    watcher._on_change(
        SimpleNamespace(data={"new_state": SimpleNamespace(attributes=Spy()), "old_state": SimpleNamespace()})
    )
    watcher._on_change(SimpleNamespace(data={"new_state": None, "old_state": SimpleNamespace()}))
    assert read == ["package"]
    assert watcher.alerts == [] and changed == []
    watcher.stop()


async def test_a_notification_that_was_there_before_is_no_news(hass, aioclient_mock) -> None:
    entry = phone_entry(hass)
    await setup(hass, aioclient_mock, entry)
    # The sensor appears at Home Assistant's start holding yesterday's notification: no old state, nothing raised.
    posted = int((dt_util.utcnow() - timedelta(minutes=5)).timestamp() * 1000)
    hass.states.async_set(
        PHONE, "x", {"package": APP, "android.title": "11", "android.text": "11 は運休", "post_time": posted}
    )
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "off"
    # A notification posted three hours ago is not news either; a recent one lasts from its own time.
    notify(hass, APP, "11", "11 は運休", 1, ago=180)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "off"
    notify(hass, APP, "11", "11 は運休", 2, ago=100)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "on"
    await later(hass, 21)
    assert hass.states.get(BINARY).state == "off"


async def test_a_notice_of_resumption_expected_keeps_the_alert(hass, aioclient_mock) -> None:
    entry = phone_entry(hass)
    await setup(hass, aioclient_mock, entry)
    notify(hass, APP, "11", "11 は運休", 1)
    await hass.async_block_till_done()
    notify(hass, APP, "11", STOPPED + " 11", 2)
    await hass.async_block_till_done()
    assert hass.states.get(BINARY).state == "on"


async def test_the_listeners_and_timers_go_when_the_entry_is_unloaded(hass, aioclient_mock) -> None:
    other = make_entry(hass, stop_id="1301", lines=("0011",))
    await setup(hass, aioclient_mock, other)
    entry = phone_entry(hass)
    before = hass.bus.async_listeners().get("state_changed", 0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    notify(hass, APP, "11", "11 は運休", 1)
    await hass.async_block_till_done()
    assert hass.bus.async_listeners().get("state_changed", 0) > before
    hub = get_hub(hass)
    assert entry.entry_id in hub._regs
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.bus.async_listeners().get("state_changed", 0) == before
    assert not hub._regs and hub._cancel_timer is None
    # Its timer is cancelled: nothing fires later, and a new notification changes nothing.
    notify(hass, APP, "11", "11 は運休", 2)
    await later(hass, 130)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_the_hub_is_let_go_with_its_last_entry(hass, aioclient_mock) -> None:
    aioclient_mock.get(INFO, json=answer())
    first, second = eki_entry(hass, "1201", ["65"]), eki_entry(hass, "1301", ["66"])
    await setup(hass, aioclient_mock, first, second)
    hub = get_hub(hass)
    assert set(hub._regs) == {first.entry_id, second.entry_id} and hub._cancel_timer is not None
    assert await hass.config_entries.async_unload(first.entry_id)
    assert set(hub._regs) == {second.entry_id} and hub._cancel_timer is not None
    assert await hass.config_entries.async_unload(second.entry_id)
    assert not hub._regs and hub._cancel_timer is None
    assert DOMAIN in hass.data


# ── The watch window ─────────────────────────────────────────────────────────────────────────────────────────────
def at(day: str, clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-{day} {clock}")


def test_a_watch_that_is_not_enabled_is_always_on() -> None:
    assert watching({}, at("21", "03:00")) and watching({"days": ["1"]}, at("22", "03:00"))


def test_a_window_inside_a_day() -> None:
    rules = {"enabled": True, "days": ["1", "2"], "start": "07:00", "end": "09:00"}
    # 2026-12-21 is a Monday.
    assert watching(rules, at("21", "07:00")) and watching(rules, at("22", "08:59"))
    assert not watching(rules, at("21", "09:00")) and not watching(rules, at("21", "06:59"))
    assert not watching(rules, at("23", "08:00"))


def test_a_window_that_passes_midnight_belongs_to_the_day_it_starts_on() -> None:
    rules = {"enabled": True, "days": ["1"], "start": "23:00", "end": "01:00"}
    assert watching(rules, at("21", "23:00"))
    assert watching(rules, at("22", "00:30"))  # Tuesday, in Monday's window
    assert not watching(rules, at("22", "01:00"))
    assert not watching(rules, at("22", "23:30"))  # Tuesday evening: Tuesday is not chosen
    assert not watching(rules, at("21", "00:30"))  # Monday just after midnight: Sunday's window
    sunday = {"enabled": True, "days": ["7"], "start": "23:00", "end": "01:00"}
    assert watching(sunday, at("21", "00:30"))


def test_no_day_means_every_day_and_no_hours_the_whole_day() -> None:
    assert watching({"enabled": True}, at("26", "12:00"))
    assert watching({"enabled": True, "days": ["6"], "start": "10:00:00", "end": "11:00:00"}, at("26", "10:30"))
    assert not watching({"enabled": True, "days": ["1"]}, at("26", "12:00"))
