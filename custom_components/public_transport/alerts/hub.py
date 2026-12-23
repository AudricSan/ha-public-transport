"""The alert sources of every entry, read once for all the entries that share a key.

An entry's alerts come from the sources it ticked. The sources that need a key are paid for or counted in a quota, so
they are asked here, not by each entry: one request per key (Ekispert), per contract and line (NAVITIME), whatever
the number of entries, every `interval` minutes (30 by default, 5 at least), and never while every entry that
needs them is paused or, for a journey, outside the watch window. A source that fails keeps the last alerts of its
entries, marked stale, and tells its error (without any key); it never touches the departures. The notifications of
the phone are listened to instead.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, SOURCE_EKISPERT, SOURCE_NAVITIME, SOURCE_PHONE
from ..providers.base import Alert, by_level
from .common import SourceError
from .config import AlertConfig
from .ekispert import fetch_information
from .navitime import fetch_link
from .phone import PhoneWatcher, parse_rules

_LOGGER = logging.getLogger(__name__)

HUB_KEY = f"{DOMAIN}_alerts"
# How often the hub looks at what is due (no request: the sources are asked every `interval` minutes).
TICK = timedelta(seconds=60)
UNEXPECTED = "{source}: unexpected error, see the log"
# The alerts of an answer that name none of the codes asked for: given to every entry of the group.
UNMATCHED = "*"


def signal(entry_id: str) -> str:
    """The signal an entry's entities listen to: its alerts changed."""
    return f"{DOMAIN}_alerts_{entry_id}"


def _digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:12]


@dataclass(eq=False)
class Registration:
    """An entry that reads alert sources: what it asked for, and when it may ask (not paused, in its watch)."""

    entry_id: str
    config: AlertConfig
    active: Callable[[datetime], bool]
    # The names of the phone rules that are followed lines, to their line ids.
    lines: dict[str, str] = field(default_factory=dict)
    on: bool = False
    alerts: dict[str, list[Alert]] = field(default_factory=dict)
    updated: dict[str, datetime] = field(default_factory=dict)
    errors: dict[str, str | None] = field(default_factory=dict)
    watcher: PhoneWatcher | None = None


class AlertHub:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._regs: dict[str, Registration] = {}
        self._lock = asyncio.Lock()
        # By group (a key, a contract): when it was last asked, and what the last answer that was read held for each
        # of the codes or links it covered. Kept while no entry is loaded, so that saving the options of an entry
        # (which reloads it) costs no new call.
        self._last: dict[str, datetime] = {}
        self._cache: dict[str, tuple[datetime, dict[str, list[Alert]]]] = {}
        self._cancel_timer: CALLBACK_TYPE | None = None
        self._cancel_stop: CALLBACK_TYPE | None = None

    # ── Entries ─────────────────────────────────────────────────────────────────────────────────────────────────
    def register(self, reg: Registration) -> None:
        self._regs[reg.entry_id] = reg
        now = dt_util.utcnow()
        # An entry that joins while it may ask is not « opening » its window: it takes what is fresh and covers it.
        reg.on = reg.active(dt_util.as_local(now))
        self._adopt(reg, now)
        if reg.config.phone:
            reg.watcher = PhoneWatcher(
                self.hass,
                reg.config.phone_entity,
                frozenset(reg.config.phone_apps),
                parse_rules(reg.config.phone_words),
                timedelta(minutes=reg.config.phone_duration),
                lambda: self._notify(reg),
                reg.lines,
            )
        if self._cancel_timer is None:
            self._cancel_timer = async_track_time_interval(self.hass, self._on_timer, TICK)
            self._cancel_stop = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._on_stop)
        if reg.config.ekispert or reg.config.navitime:
            # The first reading, once Home Assistant runs (at once when it does).
            async_at_started(self.hass, self._first)

    def unregister(self, entry_id: str) -> None:
        reg = self._regs.pop(entry_id, None)
        if reg is not None and reg.watcher is not None:
            reg.watcher.stop()
        if not self._regs:
            self._shutdown()

    @callback
    def _shutdown(self) -> None:
        for cancel in (self._cancel_timer, self._cancel_stop):
            if cancel is not None:
                with contextlib.suppress(ValueError, KeyError):  # an event listener that already fired
                    cancel()
        self._cancel_timer = self._cancel_stop = None

    @callback
    def _on_stop(self, _event: Event) -> None:
        for reg in self._regs.values():
            if reg.watcher is not None:
                reg.watcher.stop()
        self._cancel_stop = None
        self._shutdown()

    def alerts_for(self, entry_id: str) -> list[Alert]:
        """The alerts of the sources other than the network's, with the phone's current ones."""
        reg = self._regs.get(entry_id)
        if reg is None:
            return []
        found = [a for items in reg.alerts.values() for a in items]
        if reg.watcher is not None:
            found += reg.watcher.alerts
        return by_level(found)

    def status_for(self, entry_id: str) -> dict[str, Any]:
        """What the diagnostics may tell of the sources: when each was read, its error, how many alerts. Never the
        alerts themselves (the text of a notification) and never a key."""
        reg = self._regs.get(entry_id)
        if reg is None:
            return {}
        names = {*reg.alerts, *reg.errors, *([SOURCE_PHONE] if reg.watcher else [])}
        return {
            name: {
                "updated": reg.updated[name].isoformat() if name in reg.updated else None,
                "error": reg.errors.get(name),
                "alerts": len(reg.watcher.alerts if name == SOURCE_PHONE and reg.watcher else reg.alerts.get(name, [])),
            }
            for name in sorted(names)
        }

    # ── Reading ─────────────────────────────────────────────────────────────────────────────────────────────────
    async def _first(self, _hass: HomeAssistant) -> None:
        await self.tick()

    async def _on_timer(self, now: datetime) -> None:
        await self.tick(now)

    async def tick(self, now: datetime | None = None) -> None:
        """Ask every source that is due: the groups of entries sharing a key, each once."""
        async with self._lock:
            now = now or dt_util.utcnow()
            local = dt_util.as_local(now)
            opened: set[str] = set()
            for reg in self._regs.values():
                on = reg.active(local)
                if on and not reg.on:
                    opened.add(reg.entry_id)
                reg.on = on
            await self._ekispert(now, opened)
            await self._navitime(now, opened)

    @staticmethod
    def _groups(reg: Registration) -> list[tuple[str, str, list[str]]]:
        """The groups an entry reads: the source, the group's id and what it covers (codes or links)."""
        config = reg.config
        groups = []
        if config.ekispert:
            groups.append((SOURCE_EKISPERT, _digest(config.ekispert_key), list(config.ekispert_lines)))
        if config.navitime:
            groups.append(
                (SOURCE_NAVITIME, _digest(config.navitime_host, config.navitime_cid), list(config.navitime_links))
            )
        return groups

    def _adopt(self, reg: Registration, now: datetime) -> None:
        """An entry that joins takes the last answer of its groups when it is fresh and covers what it asks for."""
        for source, group, keys in self._groups(reg):
            cached = self._cache.get(group)
            if cached and now - cached[0] < timedelta(minutes=reg.config.interval) and set(keys) <= cached[1].keys():
                reg.alerts[source] = _united(cached[1], keys)
                reg.updated[source] = cached[0]
                reg.errors[source] = None

    def _due(self, group: str, active: list[Registration], keys: set[str], opened: set[str], now: datetime) -> bool:
        """A group is asked when an entry of it opens its window, then every interval (the shortest of its entries),
        and at once when an entry asks for what its last answer did not cover (unless that attempt failed: no
        storm of requests against a source that is down)."""
        if not active:
            return False
        if any(reg.entry_id in opened for reg in active):
            return True
        last, cached = self._last.get(group), self._cache.get(group)
        if last is None or now - last >= timedelta(minutes=min(reg.config.interval for reg in active)):
            return True
        return cached is not None and cached[0] == last and not keys <= cached[1].keys()

    @callback
    def _notify(self, reg: Registration) -> None:
        async_dispatcher_send(self.hass, signal(reg.entry_id))

    def _done(
        self, group: str, regs: list[Registration], source: str, answer: dict[str, list[Alert]], now: datetime
    ) -> None:
        self._cache[group] = (now, answer)
        for reg in regs:
            keys = next((wanted for _, name, wanted in self._groups(reg) if name == group), [])
            reg.alerts[source] = _united(answer, keys)
            reg.updated[source] = now
            reg.errors[source] = None
            self._notify(reg)

    def _failed(self, regs: list[Registration], source: str, message: str) -> None:
        """The last alerts stay, told stale, with the error."""
        for reg in regs:
            reg.alerts[source] = [replace(a, stale=True) for a in reg.alerts.get(source, [])]
            reg.errors[source] = message
            self._notify(reg)

    def _idle(self, regs: list[Registration], source: str) -> None:
        """Entries that may not ask now (paused, outside their watch): what they had stays, told stale."""
        for reg in regs:
            if any(not a.stale for a in reg.alerts.get(source, [])):
                reg.alerts[source] = [replace(a, stale=True) for a in reg.alerts[source]]
                self._notify(reg)

    def _problem(self, source: str, err: BaseException) -> str:
        if isinstance(err, SourceError):
            return str(err)
        _LOGGER.error("%s alerts failed unexpectedly (%s)", source, type(err).__name__)
        return UNEXPECTED.format(source=source)

    def _grouped(self, source: str) -> dict[str, list[Registration]]:
        groups: dict[str, list[Registration]] = {}
        for reg in self._regs.values():
            for name, group, _ in self._groups(reg):
                if name == source:
                    groups.setdefault(group, []).append(reg)
        return groups

    async def _ekispert(self, now: datetime, opened: set[str]) -> None:
        for group, regs in self._grouped(SOURCE_EKISPERT).items():
            active = [reg for reg in regs if reg.on]
            self._idle([reg for reg in regs if not reg.on], SOURCE_EKISPERT)
            codes = sorted({code for reg in active for code in reg.config.ekispert_lines})
            if not self._due(group, active, set(codes), opened, now):
                continue
            self._last[group] = now
            try:
                session = async_get_clientsession(self.hass)
                found = await fetch_information(session, active[0].config.ekispert_key, codes)
            except Exception as err:  # noqa: BLE001
                self._failed(active, SOURCE_EKISPERT, self._problem("Ekispert", err))
                continue
            # By the code of the line. An alert whose code is none of those asked for (the answer is filtered by the
            # request, so it does concern one of the lines) goes to every entry of the group, under `*`.
            answer: dict[str, list[Alert]] = {code: [] for code in codes}
            answer[UNMATCHED] = []
            for code, alert in found:
                answer.get(code, answer[UNMATCHED]).append(alert)
            self._done(group, active, SOURCE_EKISPERT, answer, now)

    async def _navitime(self, now: datetime, opened: set[str]) -> None:
        for group, regs in self._grouped(SOURCE_NAVITIME).items():
            active = [reg for reg in regs if reg.on]
            self._idle([reg for reg in regs if not reg.on], SOURCE_NAVITIME)
            links = sorted({link for reg in active for link in reg.config.navitime_links})
            if not self._due(group, active, set(links), opened, now):
                continue
            self._last[group] = now
            host, cid = active[0].config.navitime_host, active[0].config.navitime_cid
            answer: dict[str, list[Alert]] = {}
            try:
                for link in links:
                    answer[link] = await fetch_link(async_get_clientsession(self.hass), host, cid, link)
            except Exception as err:  # noqa: BLE001
                self._failed(active, SOURCE_NAVITIME, self._problem("NAVITIME", err))
                continue
            self._done(group, active, SOURCE_NAVITIME, answer, now)


def _united(answer: dict[str, list[Alert]], keys: list[str]) -> list[Alert]:
    """The alerts of an answer for the codes or links an entry asked for, each once, and the unmatched ones."""
    unique = {a.id: a for key in [*keys, UNMATCHED] for a in answer.get(key, [])}
    return list(unique.values())


def async_get_hub(hass: HomeAssistant) -> AlertHub:
    if (hub := hass.data.get(HUB_KEY)) is None:
        hub = hass.data[HUB_KEY] = AlertHub(hass)
    return hub


def get_hub(hass: HomeAssistant) -> AlertHub | None:
    return hass.data.get(HUB_KEY)
