"""What the alert sources share: the answers read leniently, the closing words, the requests with a key that never
shows in an error, and the watch window."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote, quote_plus

import aiohttp
from homeassistant.util import dt as dt_util
from yarl import URL

# Words of a notice that the trains run again: the alert is closed instead of raised. A source that says it in a field
# of its own uses `NORMAL` there alone; the free text of a phone notification may use all three.
NORMAL = ("平常運転",)
CLOSING_WORDS = ("平常運転", "運転再開", "平常")
# What follows a closing word when it announces the return instead of telling it (« 運転再開見込み »: resumption
# expected, which is said while the service is still stopped).
FUTURE = ("見込", "予定", "まで")
HTTP_TIMEOUT = 20


class SourceError(Exception):
    """A source could not be read. The message is safe to log and to show: it never holds a key or an address."""


class ForbiddenError(SourceError):
    """The source refused the key (HTTP 401 or 403)."""


def as_list(value: Any) -> list[Any]:
    """What an answer calls a list, whatever its shape: absent, empty, one object, or an array."""
    if value is None or value == "" or value == {}:
        return []
    return list(value) if isinstance(value, list | tuple) else [value]


def text_of(value: Any) -> str:
    """A text, whatever the answer holds (a number, an object, nothing)."""
    return value.strip() if isinstance(value, str) else (str(value) if isinstance(value, int | float) else "")


def closes(*texts: str, words: tuple[str, ...] = CLOSING_WORDS) -> bool:
    """Whether a notice says the service is back to normal: a closing word that is not followed by « expected »,
    « planned » or « until »."""
    for text in texts:
        for word in words:
            start = text.find(word)
            while start >= 0:
                end = start + len(word)
                if not any(future in text[end : end + 8] for future in FUTURE):
                    return True
                start = text.find(word, end)
    return False


def parse_time(value: Any) -> datetime | None:
    stamp = dt_util.parse_datetime(value) if isinstance(value, str) else None
    return dt_util.as_utc(stamp) if stamp else None


def redactor(*secrets: str | None) -> Callable[[str], str]:
    """A function that hides the secrets in a text, as typed and as an address writes them."""
    forms: set[str] = set()
    for secret in secrets:
        if secret:
            sent = URL.build(query={"k": secret}).raw_query_string.partition("=")[2]
            forms |= {secret, quote(secret), quote(secret, safe=""), quote_plus(secret), sent}
    ordered = sorted(forms, key=len, reverse=True)

    def hide(text: str) -> str:
        for form in ordered:
            text = text.replace(form, "***")
        return text

    return hide


async def request_json(
    session: aiohttp.ClientSession,
    url: str,
    *,
    label: str,
    secrets: tuple[str | None, ...],
    forbidden: str,
    params: Mapping[str, str] | None = None,
) -> Any:
    """The JSON answer of a source, its errors told as `SourceError`: no address, no key, and no chained error (the
    client's own error holds the address). Redirects are never followed, so that a key goes to the host asked."""
    hide = redactor(*secrets)
    try:
        async with session.get(
            url,
            params=params,
            allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT),
        ) as resp:
            status = resp.status
            if status == 429:
                raise SourceError(f"{label}: quota reached (HTTP 429)")
            if status in (401, 403):
                raise ForbiddenError(forbidden)
            if status == 400:
                raise SourceError(f"{label}: a parameter was refused (HTTP 400)")
            if status >= 300:
                raise SourceError(f"{label}: unavailable (HTTP {status})")
            try:
                return await resp.json(content_type=None)
            except (ValueError, aiohttp.ClientError):
                raise SourceError(f"{label}: the answer is not readable") from None
    except SourceError:
        raise
    except TimeoutError:
        raise SourceError(f"{label}: no answer in time") from None
    except aiohttp.ClientError as err:
        # The kind of error only: its text may quote the address.
        raise SourceError(hide(f"{label}: cannot be reached ({type(err).__name__})")) from None


def watching(rules: Mapping[str, Any], now: datetime) -> bool:
    """Whether `now` (local) is in the watch window: weekdays (ISO numbers, none: every day) and a daily range that
    may pass midnight (the weekday is the one the range starts on). Not enabled: always."""
    if not rules.get("enabled"):
        return True
    days = {str(day) for day in rules.get("days") or ()} or set("1234567")
    start, end = (rules.get("start") or "")[:5], (rules.get("end") or "")[:5]
    today, yesterday = str(now.isoweekday()), str((now - timedelta(days=1)).isoweekday())
    if not start or not end or start == end:
        return today in days
    clock = now.strftime("%H:%M")
    if start < end:
        return today in days and start <= clock < end
    return (clock >= start and today in days) or (clock < end and yesterday in days)
