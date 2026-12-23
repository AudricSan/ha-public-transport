"""Ekispert (駅すぱあと) traffic information, the `rescuenow` service of its REST API.

The alert function is not among the free ones of Ekispert (https://docs.ekispert.com/v1/le/api/): it needs a paid key,
and the free terms limit use to a website or the like. Every call counts in the quota of the key. The information is
broadcast from 15 minutes of delay for the JR lines around Tokyo and 30 minutes elsewhere, so that no alert says
nothing of the punctuality of a train.
"""

from __future__ import annotations

from typing import Any

import aiohttp

from ..const import SOURCE_EKISPERT, SOURCE_NAMES
from ..providers.base import Alert
from .common import NORMAL, as_list, closes, parse_time, request_json, text_of

INFORMATION_URL = "https://api.ekispert.jp/v1/json/operationLine/service/rescuenow/information"
LINES_URL = "https://api.ekispert.jp/v1/json/operationLine"
LABEL = "Ekispert"
FORBIDDEN = (
    "Ekispert refused the request (HTTP 403): the key is wrong, or the alert function (rescuenow) is not part of the "
    "contract of this key. It is not among the free functions: a paid key is needed"
)
SEVERE = ("運転見合わせ", "運休", "不通", "中止")
DELAY = ("遅延", "遅れ")


def _name(value: Any) -> str:
    """A name that an answer gives as a text, or as an object with a `Name`."""
    return text_of(value.get("Name")) if isinstance(value, dict) else text_of(value)


def _sections(item: dict[str, Any]) -> str:
    """The stretches the notice names: « A - B », for each `Section`."""
    stretches = []
    for section in as_list(item.get("Section")):
        points = [
            _name(point.get("Station")) if isinstance(point, dict) else _name(point)
            for point in as_list(section.get("Point") if isinstance(section, dict) else None)
        ]
        if names := [name for name in points if name]:
            stretches.append(" - ".join(names))
    return ", ".join(stretches)


def _comment(item: dict[str, Any]) -> str:
    """The long comment, else the short one (a comment is an object, a list of them, or a text)."""
    comments = as_list(item.get("Comment"))
    by_kind = {
        text_of(c.get("status")): text_of(c.get("text")) for c in comments if isinstance(c, dict) and c.get("text")
    }
    plain = [c for c in comments if isinstance(c, str) and c.strip()]
    return by_kind.get("long") or by_kind.get("short") or next(iter(by_kind.values()), "") or " ".join(plain)


def parse_information(data: Any) -> list[tuple[str, Alert]]:
    """The alerts of an answer, each with the code of the line it concerns. The answer may have no information
    (absent, empty), a single one as an object, or an array; so may each list inside it."""
    result = data.get("ResultSet") if isinstance(data, dict) else None
    found: list[tuple[str, Alert]] = []
    for item in as_list(result.get("Information") if isinstance(result, dict) else None):
        if not isinstance(item, dict):
            continue
        status, title, comment = text_of(item.get("status")), text_of(item.get("Title")), _comment(item)
        # The service says it is back to normal in its `status`; a title that speaks of a resumption does not.
        if closes(status, words=NORMAL):
            continue
        stretches = _sections(item)
        description = " ".join(part for part in (comment, f"({stretches})" if stretches else "") if part)
        level = 3 if any(word in status + title for word in SEVERE) else 2 if any(w in status for w in DELAY) else 1
        stamp = text_of(item.get("Datetime"))
        for line in [ln for ln in as_list(item.get("Line")) if isinstance(ln, dict)] or [{}]:
            code = text_of(line.get("code"))
            if not code:
                continue
            name = _name(line)
            found.append(
                (
                    code,
                    Alert(
                        id=f"{SOURCE_EKISPERT}:{code}:{status}:{stamp}",
                        title=": ".join(part for part in (name, title or status) if part) or status or code,
                        description=description,
                        level=level,
                        start=parse_time(stamp),
                        source=SOURCE_NAMES[SOURCE_EKISPERT],
                    ),
                )
            )
    return found


async def fetch_information(session: aiohttp.ClientSession, key: str, codes: list[str]) -> list[tuple[str, Alert]]:
    """One request for all the lines (their codes joined by `:`), the key in the query as the API asks."""
    data = await request_json(
        session,
        INFORMATION_URL,
        label=LABEL,
        secrets=(key,),
        forbidden=FORBIDDEN,
        params={"key": key, "operationLineCode": ":".join(codes)},
    )
    return parse_information(data)


async def fetch_lines(session: aiohttp.ClientSession, key: str) -> dict[str, str]:
    """The lines that have traffic information (code to name), for the user to pick the ones to watch."""
    data = await request_json(
        session,
        LINES_URL,
        label=LABEL,
        secrets=(key,),
        forbidden=FORBIDDEN,
        params={"key": key, "serviceInformationProvider": "rescuenow"},
    )
    result = data.get("ResultSet") if isinstance(data, dict) else None
    lines = as_list(result.get("Line") if isinstance(result, dict) else None)
    return {
        text_of(ln.get("code")): _name(ln) or text_of(ln.get("code"))
        for ln in lines
        if isinstance(ln, dict) and text_of(ln.get("code"))
    }
