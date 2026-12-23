"""Small trains and trams of Japan from the GTFS Data Repository (https://gtfs-data.jp), with no key.

The repository (GTFS/GTFS-RT Open Data Repository of Japan) gathers the open data of local operators that the ODPT does
not carry. Built on the GTFS provider like ODPT: each network is one feed of the repository, whose
`feed.zip?rid=current` answers with a redirect to the file of the day. Two Toyama trams also publish a GTFS-RT feed;
none publishes alerts. The names come in Japanese, with the English ones in translations.txt (some feeds have the kana
only, or hardly any English: the Japanese name stays then).

Each feed has its own licence and credit, shown with the data. The networks of the list are those whose licence (CC0,
CC BY 4.0, CC BY 2.1 JP) lets a third party use the data.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import ClassVar

from .gtfs import GtfsNetwork, GtfsStatic
from .japan import JapanProvider

API = "https://api.gtfs-data.jp/v2"
REPOSITORY = "GTFS Data Repository"


@dataclass(frozen=True, slots=True)
class _Feed:
    """A feed of the repository: its organisation and id there, and what the credit and the display need."""

    org: str
    feed: str
    id: str
    name: str
    area: str
    licence: str
    holder: str  # who the data is credited to
    trip_updates: str = ""  # the GTFS-RT feed of the trip updates, when there is one
    mode: str | None = None  # the mode of every line, when the feed declares another one

    def network(self) -> GtfsNetwork:
        return GtfsNetwork(
            id=self.id,
            name=self.name,
            area=self.area,
            gtfs_url=f"{API}/organizations/{self.org}/feeds/{self.feed}/files/feed.zip?rid=current",
            realtime_urls=(self.trip_updates,) if self.trip_updates else (),
        )

    @property
    def credit(self) -> str:
        return f"Data: {self.holder} / {REPOSITORY} ({self.licence})"


# Toyama Chiho Railway declares every line of its tram as a bus (route_type 3): its mode is corrected (`mode`). The DMV
# of the Asa Coast Railway, a road and rail vehicle, is declared a bus too, and left so: it is no train nor tram.
_FEEDS = (
    _Feed(
        "hirosakicity",
        "kounan-tetsudou",
        "konan-railway",
        "Konan Railway",
        "Aomori",
        "CC BY 4.0",
        "Hirosaki City (弘前市)",
    ),
    _Feed(
        "yamagatatetsudo",
        "flowerliner",
        "yamagata-railway",
        "Yamagata Railway (Flower Nagai Line)",
        "Yamagata",
        "CC BY 4.0",
        "山形鉄道株式会社",
    ),
    _Feed(
        "chitetsu",
        "chitetsushinaidensha",
        "toyama-tram",
        "Toyama Chiho Railway city tram",
        "Toyama",
        "CC0 1.0",
        "富山地方鉄道株式会社",
        trip_updates="https://gtfs-rt-files.buscatch.jp/toyama/chitetsu_tram/TripUpdates.pb",
        mode="tram",
    ),
    _Feed(
        "manyosen",
        "manyosen",
        "manyosen",
        "Manyosen",
        "Takaoka, Toyama",
        "CC0 1.0",
        "万葉線株式会社",
        trip_updates="https://gtfs-rt-files.buscatch.jp/toyama/manyo_line/TripUpdates.pb",
    ),
    _Feed("aketetsu", "akechirailway", "akechi-railway", "Akechi Railway", "Gifu", "CC BY 4.0", "明知鉄道"),
    _Feed("isetetu", "iserailway", "ise-railway", "Ise Railway", "Mie", "CC BY 4.0", "伊勢鉄道"),
    _Feed(
        "asatetu",
        "asakaigantetsudo",
        "asa-coast-railway",
        "Asa Coast Railway (DMV)",
        "Tokushima, Kochi",
        "CC BY 4.0",
        "阿佐海岸鉄道株式会社",
    ),
    _Feed(
        "tosaden-kotsu",
        "GTFS-Tosadentraffic_Streetcar",
        "tosaden-tram",
        "Tosaden Kotsu tram",
        "Kochi",
        "CC BY 4.0",
        "とさでん交通株式会社",
    ),
    _Feed(
        "kumamoto-shiden",
        "kumamotoshiden",
        "kumamoto-tram",
        "Kumamoto City Tram",
        "Kumamoto",
        "CC BY 2.1 JP",
        "熊本市交通局",
    ),
    _Feed(
        "kumamotodentetsu",
        "kumamotodentetsu",
        "kumamoto-electric-railway",
        "Kumamoto Electric Railway",
        "Kumamoto",
        "CC0 1.0",
        "熊本電鉄",
    ),
)
NETWORKS = tuple(feed.network() for feed in _FEEDS)
_BY_ID = {feed.id: feed for feed in _FEEDS}


class GtfsJpProvider(JapanProvider):
    """A network of the GTFS Data Repository: its GTFS zip, and its GTFS-RT feed when it has one."""

    id = "gtfs-jp"
    name = "GTFS-JP"
    area = "Japan"
    url = "https://gtfs-data.jp"
    needs_network = True
    # No key is needed: one typed for another provider of a journey (ODPT) is never sent here (`_auth`).
    api_key_mode = "optional"
    journeys = True
    networks: ClassVar[tuple[GtfsNetwork, ...]] = NETWORKS
    cache_prefix = "gtfs-jp-"

    @property
    def attribution(self) -> str:
        feed = _BY_ID.get(self.feed.id)
        return feed.credit if feed else f"Data: {self.network_name} / {REPOSITORY}"

    def _auth(self, url: str, *, download: bool) -> tuple[dict[str, str], dict[str, str]]:
        # The repository and its real-time servers know no key: the one of a journey's other companies stays with them.
        return {}, {}

    def _adjust(self, static: GtfsStatic) -> None:
        feed = _BY_ID.get(self.feed.id)
        for line_id, line in static.lines.items():
            # An ideographic space (U+3000) of a line's name is a plain one; the mode is the network's when it has one.
            short, long = _spaced(line.short_name), _spaced(line.long_name or "")
            fixed = replace(
                line,
                short_name=short,
                # Two names that read alike (a short and a long one translated to the same text) are one.
                long_name=long if long and long != short else None,
                mode=(feed.mode if feed and feed.mode else None) or line.mode,
            )
            if fixed != line:
                static.lines[line_id] = fixed


def _spaced(text: str) -> str:
    return " ".join(text.replace("　", " ").split())
