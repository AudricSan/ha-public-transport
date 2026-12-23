"""The subways of Fukuoka and Nagoya, from the open timetables of their cities, with no key.

Both cities publish their timetable as spreadsheets under a CC BY licence (`providers/open_data.py` does the downloading
and makes the GTFS zip; `fukuoka.py` and `nagoya.py` read the files of each city, the stations' places and English names
are in `open_subway_data.py`). Scheduled times only: no real time, no alerts, no platform.
"""

from __future__ import annotations

from datetime import date
from typing import ClassVar

from . import fukuoka, nagoya
from .base import ProviderError
from .gtfs import GtfsNetwork
from .open_data import Built, OpenDataProvider, Source

_READERS = {fukuoka.NETWORK.id: fukuoka, nagoya.NETWORK.id: nagoya}


class OpenSubwayProvider(OpenDataProvider):
    """A subway whose city publishes its timetable as open spreadsheets (Fukuoka, Nagoya)."""

    id = "open-subway"
    name = "Subway open data"
    area = "Japan"
    url = "https://data.bodik.jp"
    networks: ClassVar[tuple[GtfsNetwork, ...]] = (fukuoka.NETWORK, nagoya.NETWORK)
    cache_prefix = "open-subway-"

    @property
    def attribution(self) -> str:
        return _READERS[self.feed.id].CREDIT

    async def _locate(self) -> list[Source]:
        if self.feed.id == fukuoka.NETWORK.id:
            return list(fukuoka.SOURCES)
        answer = await self._json(nagoya.PACKAGE)
        if not isinstance(answer, dict) or not isinstance(answer.get("result"), dict):
            raise ProviderError(f"The {self.network_name} catalogue answered something unexpected")
        return nagoya.choose(answer["result"])

    def _build(self, files: dict[str, bytes], sources: list[Source], today: date) -> Built:
        return _READERS[self.feed.id].build(files, sources, today)
