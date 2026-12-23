"""Alerts from the notifications of the phone (the Home Assistant Android app's « Last notification » sensor).

Only the apps the user chose are read: the sensor's `package` is looked at first, and the title and the text of a
notification of another app are never read, kept or logged. The sensor holds the last notification only, so the
changes of its state are listened to, not polled.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from ..const import SOURCE_NAMES, SOURCE_PHONE
from ..providers.base import Alert
from .common import closes, text_of

MAX_TEXT = 300


@dataclass(frozen=True, slots=True)
class Rule:
    """The words that tell a notification concerns a line (or a stretch): its name is the alert's title."""

    name: str
    words: tuple[str, ...]


def parse_rules(text: str) -> list[Rule]:
    """Rules from lines `Name = word, word` (a line with no `=` is a name that is its own word)."""
    rules = []
    for raw in text.splitlines():
        name, sep, rest = raw.partition("=")
        name = name.strip()
        words = tuple(w.strip() for w in rest.replace("、", ",").split(",") if w.strip()) if sep else (name,)
        if name and words:
            rules.append(Rule(name, words))
    return rules


def _posted(value: Any) -> datetime | None:
    """The time a notification was posted (`post_time`: milliseconds since the epoch), when the sensor tells."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, dt_util.UTC)
    except (OverflowError, OSError, ValueError):
        return None


class PhoneWatcher:
    """Listens to the sensor of one entry and keeps the alerts it raises, each for a time or until a notice of the
    return to normal."""

    def __init__(
        self,
        hass: HomeAssistant,
        entity_id: str,
        apps: frozenset[str],
        rules: list[Rule],
        duration: timedelta,
        changed: Callable[[], None],
        lines: dict[str, str] | None = None,
    ) -> None:
        self._hass = hass
        self._apps = apps
        self._rules = rules
        self._duration = duration
        self._changed = changed
        self._lines = lines or {}
        self._alerts: dict[str, Alert] = {}
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._last_post: Any = None
        self._unsub = async_track_state_change_event(hass, [entity_id], self._on_change)

    @property
    def alerts(self) -> list[Alert]:
        return list(self._alerts.values())

    @callback
    def _on_change(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        # A sensor restored at Home Assistant's start has no old state: its notification is yesterday's, not news.
        if state is None or event.data["old_state"] is None:
            return
        attributes = state.attributes
        # Nothing else of a notification is read before the app is known to be one of those chosen.
        if attributes.get("package") not in self._apps:
            return
        post = attributes.get("post_time")
        if post is not None and post == self._last_post:
            return
        self._last_post = post
        title, body = text_of(attributes.get("android.title")), text_of(attributes.get("android.text"))
        haystack = f"{title}\n{body}".casefold()
        posted = _posted(post)
        for rule in self._rules:
            if any(word.casefold() in haystack for word in rule.words):
                if closes(title, body):
                    self._close(rule.name)
                else:
                    self._raise(rule, title, body, posted)

    def _raise(self, rule: Rule, title: str, body: str, posted: datetime | None) -> None:
        """The alert lasts from the time the notification was posted (else from now): one that is older than the
        duration is no news."""
        now = dt_util.utcnow()
        start = min(posted, now) if posted else now
        if start + self._duration <= now:
            return
        self._cancel(rule.name)
        line = self._lines.get(rule.name)
        self._alerts[rule.name] = Alert(
            id=f"{SOURCE_PHONE}:{rule.name}",
            title=rule.name,
            description=(body or title)[:MAX_TEXT],
            level=2,
            line_ids=(line,) if line else (),
            start=start,
            end=start + self._duration,
            source=SOURCE_NAMES[SOURCE_PHONE],
        )

        @callback
        def expire(_now: datetime) -> None:
            self._close(rule.name)

        self._timers[rule.name] = async_call_later(self._hass, start + self._duration - now, expire)
        self._changed()

    def _close(self, name: str) -> None:
        if self._alerts.pop(name, None) is not None:
            self._changed()
        self._cancel(name)

    def _cancel(self, name: str) -> None:
        if cancel := self._timers.pop(name, None):
            cancel()

    @callback
    def stop(self) -> None:
        self._unsub()
        for name in list(self._timers):
            self._cancel(name)
        self._alerts.clear()
