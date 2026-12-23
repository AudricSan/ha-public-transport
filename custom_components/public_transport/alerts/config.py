"""The alert sources of an entry, read from its options."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..const import (
    CONF_ALERT_INTERVAL,
    CONF_ALERT_SOURCES,
    CONF_EKISPERT_KEY,
    CONF_EKISPERT_LINES,
    CONF_NAVITIME_CID,
    CONF_NAVITIME_HOST,
    CONF_NAVITIME_LINKS,
    CONF_PHONE_APPS,
    CONF_PHONE_DURATION,
    CONF_PHONE_ENTITY,
    CONF_PHONE_WORDS,
    CONF_WATCH,
    DEFAULT_ALERT_INTERVAL,
    DEFAULT_ALERT_SOURCES,
    DEFAULT_PHONE_DURATION,
    MAX_ALERT_INTERVAL,
    MIN_ALERT_INTERVAL,
    SOURCE_EKISPERT,
    SOURCE_NAVITIME,
    SOURCE_NETWORK,
    SOURCE_PHONE,
)

# Every option of the alert sources: kept when the other options are saved.
ALERT_KEYS = (
    CONF_ALERT_SOURCES,
    CONF_EKISPERT_KEY,
    CONF_EKISPERT_LINES,
    CONF_NAVITIME_HOST,
    CONF_NAVITIME_CID,
    CONF_NAVITIME_LINKS,
    CONF_PHONE_ENTITY,
    CONF_PHONE_APPS,
    CONF_PHONE_WORDS,
    CONF_PHONE_DURATION,
    CONF_ALERT_INTERVAL,
    CONF_WATCH,
)


def _texts(value: Any) -> tuple[str, ...]:
    return tuple(str(v).strip() for v in value or () if str(v).strip())


def _codes(value: Any) -> tuple[str, ...]:
    """Line codes: one or several in an item (the API separates the values of a filter by `:`)."""
    return tuple(dict.fromkeys(code for item in _texts(value) for code in item.replace(",", ":").split(":") if code))


@dataclass(frozen=True, slots=True)
class AlertConfig:
    """What an entry asks of the alert sources. An entry with no `alert_sources` option (made before the option
    existed) keeps the alerts of its network, as it always had."""

    sources: tuple[str, ...] = DEFAULT_ALERT_SOURCES
    ekispert_key: str = ""
    ekispert_lines: tuple[str, ...] = ()
    navitime_host: str = ""
    navitime_cid: str = ""
    navitime_links: tuple[str, ...] = ()
    phone_entity: str = ""
    phone_apps: tuple[str, ...] = ()
    phone_words: str = ""
    phone_duration: int = DEFAULT_PHONE_DURATION
    interval: int = DEFAULT_ALERT_INTERVAL
    watch: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> AlertConfig:
        # Only an absent option means the default: an empty list is « no source ».
        chosen = options.get(CONF_ALERT_SOURCES)
        return cls(
            sources=DEFAULT_ALERT_SOURCES if chosen is None else _texts(chosen),
            ekispert_key=str(options.get(CONF_EKISPERT_KEY) or "").strip(),
            ekispert_lines=_codes(options.get(CONF_EKISPERT_LINES)),
            navitime_host=str(options.get(CONF_NAVITIME_HOST) or "").strip().lower(),
            navitime_cid=str(options.get(CONF_NAVITIME_CID) or "").strip(),
            navitime_links=_texts(options.get(CONF_NAVITIME_LINKS)),
            phone_entity=str(options.get(CONF_PHONE_ENTITY) or "").strip(),
            phone_apps=_texts(options.get(CONF_PHONE_APPS)),
            phone_words=str(options.get(CONF_PHONE_WORDS) or ""),
            phone_duration=int(options.get(CONF_PHONE_DURATION) or DEFAULT_PHONE_DURATION),
            interval=min(
                MAX_ALERT_INTERVAL,
                max(MIN_ALERT_INTERVAL, int(options.get(CONF_ALERT_INTERVAL) or DEFAULT_ALERT_INTERVAL)),
            ),
            watch=options.get(CONF_WATCH) or {},
        )

    @property
    def network(self) -> bool:
        return SOURCE_NETWORK in self.sources

    @property
    def ekispert(self) -> bool:
        return SOURCE_EKISPERT in self.sources and bool(self.ekispert_key and self.ekispert_lines)

    @property
    def navitime(self) -> bool:
        return SOURCE_NAVITIME in self.sources and bool(
            self.navitime_host and self.navitime_cid and self.navitime_links
        )

    @property
    def phone(self) -> bool:
        return SOURCE_PHONE in self.sources and bool(self.phone_entity and self.phone_apps and self.phone_words.strip())

    @property
    def extra(self) -> bool:
        """Whether a source other than the network's is on."""
        return self.ekispert or self.navitime or self.phone
