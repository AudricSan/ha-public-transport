"""Operators that publish their timetable as open files, but not as GTFS: downloaded, read, made into a GTFS zip.

Some Japanese subways publish their timetables as spreadsheets under an open licence (the City of Fukuoka, the City of
Nagoya). This provider downloads the files of the operator in memory, has the operator's reader turn them into trains
(`Built`), and writes the result as a GTFS zip in the usual place (`<slug>.zip`), so that the GTFS provider and the
journey engine work on it without changes. Nothing else is kept from the files.

- Politely: the files are small and few, asked for again at most once a day (`STATIC_REFRESH`) with their ETag and
  Last-Modified, and with what the publisher says of their version (a date), so that an unchanged file is not even asked
  for. The integration says who it is in its `User-Agent`. The zip holds a calendar of about 13 months from the day it
  is made, and the files are kept in no place: once a month (`REBUILD_AFTER`) they are all downloaded again, changed or
  not, and the zip is made again, so that the calendar never runs out.
- A file that cannot be read (another format, a layout that changed) is a `ProviderError`: the zip made before stays.
  The timetable is written to the zip, and what the files said of themselves to the metadata file, only after the
  whole of it was read.
- No key: the one of a journey's other companies (ODPT) never goes to the hosts of the operators.
"""

from __future__ import annotations

import json
import logging
import time
from abc import abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import aiohttp

from .base import ProviderError, ProviderRateLimitError
from .gtfs import DOWNLOAD_TIMEOUT, GtfsStatic, _read_json, _write_json
from .japan import USER_AGENT, JapanProvider

_LOGGER = logging.getLogger(__name__)

# What the zip is made of changes with this number: bumped whenever the way it is built does.
BUILD_VERSION = 1
# The zip is made again, from all the files, this long after it was made.
REBUILD_AFTER = timedelta(days=30)
# Japan keeps one time all year (UTC+9, no daylight saving).
JAPAN = timedelta(hours=9)
# A file bigger than this is not a timetable.
MAX_DOWNLOAD = 64 << 20


@dataclass(frozen=True, slots=True)
class Source:
    """A file of the operator: where it is, what it is called, and what the publisher says of its version (a date)."""

    url: str
    name: str
    version: str = ""


@dataclass(slots=True)
class Built:
    """What the operator's reader made of its files: the GTFS zip, and what is told of it (dates, counts)."""

    data: bytes
    info: dict[str, Any] = field(default_factory=dict)


class OpenDataProvider(JapanProvider):
    """A network whose timetable is made from the open files of its operator; a subclass fills in the operators."""

    needs_network = True
    # No key is needed: one typed for another provider of a journey (ODPT) is never sent here (`_auth`).
    api_key_mode = "optional"
    journeys = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._info: dict[str, Any] = {}

    # ── What the operator's subclass says ───────────────────────────────────────────────────────────────────────────
    @abstractmethod
    async def _locate(self) -> list[Source]:
        """The files that make the network's timetable (asking the publisher's catalogue when it has one)."""

    @abstractmethod
    def _build(self, files: dict[str, bytes], sources: list[Source], today: date) -> Built:
        """The trains the files show, as a GTFS zip (blocking: run in the executor). `files` are by `Source.url`; what
        cannot be read is a `ProviderError`."""

    # ── The timetable ───────────────────────────────────────────────────────────────────────────────────────────────
    def _auth(self, url: str, *, download: bool) -> tuple[dict[str, str], dict[str, str]]:
        # The open files and their catalogue know no key: the one of a journey's other companies stays with them.
        return {}, {}

    def sources(self) -> dict[str, Any]:
        """What the files said of themselves when the timetable was made (their dates), for the diagnostics."""
        return self._info

    async def _load_static_locked(self, *, refresh: bool) -> GtfsStatic:
        static = await super()._load_static_locked(refresh=refresh)
        self._info = (await self._executor(_read_json, self._paths()[1])).get("info", {})
        return static

    async def _download(self, path: Path, meta_path: Path, meta: dict[str, Any]) -> None:
        sources = await self._locate()
        due = time.time() - float(meta.get("built") or 0) >= REBUILD_AFTER.total_seconds()
        known: dict[str, dict[str, Any]] = {} if due or meta.get("build") != BUILD_VERSION else meta.get("files") or {}
        bodies: dict[str, bytes] = {}
        state: dict[str, dict[str, Any]] = {}
        for source in sources:
            old = known.get(source.url) or {}
            if source.version and old.get("version") == source.version:
                state[source.url] = old
                continue
            headers = {"If-None-Match": old["etag"]} if old.get("etag") else {}
            if old.get("last_modified"):
                headers["If-Modified-Since"] = old["last_modified"]
            status, body, got = await self._get(source.url, headers)
            if status == 304:
                state[source.url] = old
            else:
                bodies[source.url] = body
                state[source.url] = {**got, "version": source.version}
        built_before = known.keys() == {s.url for s in sources} and await self._executor(path.exists)
        if not bodies and built_before and meta.get("url") == self.feed.gtfs_url:
            await self._executor(_write_json, meta_path, {**meta, "fetched": time.time()})
            return
        # A file unchanged is read again with the others: the zip is made from all of them.
        for source in sources:
            if source.url not in bodies:
                bodies[source.url] = (await self._get(source.url, {}))[1]
        try:
            built = await self._executor(self._build, bodies, sources, (datetime.now(UTC) + JAPAN).date())
        except ProviderError:
            raise
        except (ValueError, KeyError, IndexError, TypeError) as err:
            raise ProviderError(f"The {self.network_name} timetable cannot be read: {err}") from err
        # What the publishers say of each file (when it was last changed) goes with what the reader says of its own.
        info = {
            **built.info,
            "files": {s.name: {"url": s.url, "last_modified": state[s.url].get("last_modified")} for s in sources},
        }
        await self._executor(_write_zip, path, built.data)
        await self._executor(
            _write_json,
            meta_path,
            {
                "url": self.feed.gtfs_url,
                "build": BUILD_VERSION,
                "built": time.time(),
                "files": state,
                "info": info,
                "fetched": time.time(),
            },
        )
        self._info = info

    async def _get(self, url: str, headers: dict[str, str]) -> tuple[int, bytes, dict[str, Any]]:
        """A file of the operator, in memory: its status (200, or 304 for one unchanged), body, ETag and date."""
        target, headers, _ = self._request(url, download=True, headers={"User-Agent": USER_AGENT, **headers})
        try:
            async with self._session.get(target, headers=headers, timeout=DOWNLOAD_TIMEOUT) as resp:
                status = resp.status
                if status == 304:
                    return 304, b"", {}
                if status == 429:
                    raise ProviderRateLimitError(f"{self.network_name} timetable quota reached")
                if status >= 400:
                    raise ProviderError(f"{self.network_name} timetable answered HTTP {status}")
                body = bytearray()
                async for chunk in resp.content.iter_chunked(1 << 16):
                    body += chunk
                    if len(body) > MAX_DOWNLOAD:
                        raise ProviderError(f"The {self.network_name} timetable is too big")
                got = {"etag": resp.headers.get("ETag"), "last_modified": resp.headers.get("Last-Modified")}
        except TimeoutError as err:
            raise ProviderError(f"Timeout while downloading the {self.network_name} timetable") from err
        except aiohttp.ClientError as err:
            raise ProviderError(f"Cannot download the {self.network_name} timetable: {err}") from err
        return status, bytes(body), got

    async def _json(self, url: str) -> Any:
        """The catalogue's answer, as data (its errors are provider errors)."""
        status, body, _ = await self._get(url, {})
        try:
            return json.loads(body)
        except ValueError as err:
            raise ProviderError(f"The {self.network_name} catalogue answered no JSON (HTTP {status})") from err


def _write_zip(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(path)
