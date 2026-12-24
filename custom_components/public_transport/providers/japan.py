"""What the providers of Japanese GTFS networks (ODPT, GTFS-JP) have in common.

Their names come in Japanese, with the English ones (and the kana) in translations.txt: Home Assistant's language picks
Japanese or English, and a search finds a stop in any of them. Their networks are a fixed list, read from the code.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import aiohttp

from .gtfs import GtfsProvider

# An honest name: the site's owner can tell who reads its pages and where to ask.
USER_AGENT = "ha-public-transport (Home Assistant integration; +https://github.com/juju35/ha-public-transport)"


class JapanProvider(GtfsProvider):
    """A GTFS provider with a built-in list of networks and names in Japanese or in English."""

    # The bikes of the GTFS networks come from the French catalogue, which knows none of Japan.
    has_mobility = False

    def __init__(self, session: aiohttp.ClientSession, api_key: str | None = None, **kwargs: Any) -> None:
        # A network of the list is read from the list, so that an address corrected in a later version reaches the
        # entries already made; another one keeps the definition stored with its entry.
        network = kwargs.get("network") or {}
        known = next((n for n in self.networks if n.id == network.get("id")), None)
        if known is not None:
            kwargs["network"] = known.as_dict()
        super().__init__(session, api_key, **kwargs)

    @property
    def _names_language(self) -> str:
        # Japanese for a Japanese Home Assistant, else English: a text with no English translation stays Japanese
        # (never the kana, which only serve the search).
        return "ja" if (self.language or "").lower().split("-")[0] == "ja" else "en"

    @property
    def _alert_languages(self) -> tuple[str, ...]:
        return (self._names_language,)


def _nth_monday(year: int, month: int, nth: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7 + 7 * (nth - 1))


def japan_holidays(year: int) -> set[date]:
    """The national holidays of a year (2022 to 2099), substitute holidays and citizens' holidays included.

    Written from the law on national holidays: the equinoxes come from the usual approximation (1980-2099), the Monday
    ones from the weekday. The one-off dates of 2019 to 2021 (the Olympic Games, the new emperor) are not known.
    """
    shift = 0.242194 * (year - 1980) - (year - 1980) // 4
    spring, autumn = int(20.8431 + shift), int(23.2488 + shift)
    fixed = {
        date(year, 1, 1),
        _nth_monday(year, 1, 2),
        date(year, 2, 11),
        date(year, 2, 23),
        date(year, 3, spring),
        date(year, 4, 29),
        date(year, 5, 3),
        date(year, 5, 4),
        date(year, 5, 5),
        _nth_monday(year, 7, 3),
        date(year, 8, 11),
        _nth_monday(year, 9, 3),
        date(year, 9, autumn),
        _nth_monday(year, 10, 2),
        date(year, 11, 3),
        date(year, 11, 23),
    }
    found = set(fixed)
    for day in sorted(fixed):
        # A holiday on a Sunday moves to the next day that is not one.
        if day.weekday() == 6:
            shifted = day + timedelta(days=1)
            while shifted in fixed:
                shifted += timedelta(days=1)
            found.add(shifted)
    # A day between two holidays is one too, unless it is a Sunday.
    for day in sorted(fixed):
        between = day + timedelta(days=1)
        if between not in found and between + timedelta(days=1) in fixed and between.weekday() != 6:
            found.add(between)
    return found
