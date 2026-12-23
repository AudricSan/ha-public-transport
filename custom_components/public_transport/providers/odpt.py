"""Trains and subways of Japan from the Public Transportation Open Data Center (ODPT, https://www.odpt.org).

Built on the GTFS provider: each operator publishes a GTFS zip, and some a GTFS-RT feed, on the ODPT servers. Toei is
served by the public server without a key; the other operators are on api.odpt.org, which needs a free consumer key
(https://developer.odpt.org) sent as the `acl:consumerKey` query parameter. The names come in Japanese, with the
English ones in translations.txt: Home Assistant's language picks one.

The operators of the list are those whose licence lets a third party use the data; the others (JR East, Tokyu, Odakyu,
Keio, Tobu, Keikyu…) publish theirs under a limited licence and are left out. Seibu is not in the ODPT either, but is a
provider of its own, built on the timetable pages of its official website (`seibu.py`).
"""

from __future__ import annotations

from typing import ClassVar
from urllib.parse import quote, quote_plus, urlsplit

from yarl import URL

from .gtfs import GtfsNetwork
from .japan import JapanProvider

PUBLIC = "https://api-public.odpt.org/api/v4"
API = "https://api.odpt.org/api/v4"
REALTIME = "/gtfs/realtime/"
# The server that needs the key, and the query parameter that carries it.
KEY_HOST = "api.odpt.org"
KEY_PARAM = "acl:consumerKey"

TOEI_CREDIT = (
    "Data: Bureau of Transportation, Tokyo Metropolitan Government / "
    "Association for Open Data of Public Transportation (CC BY 4.0)"
)
CREDIT = (
    "Source: Public Transportation Open Data Center. Accuracy and completeness are not guaranteed; "
    "do not contact the operator about this data"
)


def _network(
    slug: str, name: str, area: str, gtfs: str, trip_updates: str = "", alerts: str = "", base: str = API
) -> GtfsNetwork:
    return GtfsNetwork(
        id=slug,
        name=name,
        area=area,
        gtfs_url=f"{base}/files/{gtfs}",
        realtime_urls=(f"{base}{REALTIME}{trip_updates}",) if trip_updates else (),
        alerts_urls=(f"{base}{REALTIME}{alerts}",) if alerts else (),
    )


NETWORKS = (
    _network(
        "toei",
        "Toei Subway",
        "Tokyo",
        "Toei/data/Toei-Train-GTFS.zip",
        "toei_odpt_train_trip_update",
        "toei_odpt_train_alert",
        base=PUBLIC,
    ),
    _network(
        "tokyo-metro",
        "Tokyo Metro",
        "Tokyo",
        "TokyoMetro/data/TokyoMetro-Train-GTFS.zip",
        alerts="tokyometro_odpt_train_alert",
    ),
    _network("mir", "Tsukuba Express", "Tokyo, Ibaraki", "MIR/data/MIR-Train-GTFS.zip", alerts="mir_odpt_train_alert"),
    _network("twr", "Rinkai Line", "Tokyo", "TWR/data/TWR-Train-GTFS.zip", alerts="twr_odpt_train_alert"),
    _network(
        "tama-monorail",
        "Tama Monorail",
        "Tokyo",
        "TamaMonorail/data/TamaMonorail-Train-GTFS.zip",
        alerts="tamamonorail_odpt_train_alert",
    ),
    _network(
        "yokohama-subway",
        "Yokohama Municipal Subway",
        "Yokohama",
        "odpt/YokohamaMunicipal/Train.zip?date=current",
        "YokohamaMunicipalTrain_trip_update",
        "YokohamaMunicipalTrain_alert",
    ),
    _network(
        "kyoto-subway",
        "Kyoto City Subway",
        "Kyoto",
        "odpt/KyotoMunicipalTransportation/Kyoto_City_Subway_GTFS.zip?date=current",
    ),
)


def _needs_key(network: GtfsNetwork) -> bool:
    return any(
        urlsplit(url).hostname == KEY_HOST for url in (network.gtfs_url, *network.realtime_urls, *network.alerts_urls)
    )


class OdptProvider(JapanProvider):
    """An operator of the ODPT: its GTFS zip, and its GTFS-RT feeds when it has some."""

    id = "odpt"
    name = "ODPT"
    area = "Japan"
    url = "https://www.odpt.org"
    needs_network = True
    api_key_mode = "optional"
    journeys = True
    networks: ClassVar[tuple[GtfsNetwork, ...]] = NETWORKS
    refuses_key = True
    cache_prefix = "odpt-"

    @classmethod
    def network_needs_key(cls, network: GtfsNetwork) -> bool:
        return _needs_key(network)

    @property
    def attribution(self) -> str:
        return TOEI_CREDIT if self.feed.id == "toei" else CREDIT

    # ── What differs from the GTFS provider ─────────────────────────────────────────────────────────────────────
    def _auth(self, url: str, *, download: bool) -> tuple[dict[str, str], dict[str, str]]:
        # The key goes to the server that asks for it, and to no other (the public one, a redirect target…).
        if self.api_key and urlsplit(url).hostname == KEY_HOST:
            return {}, {KEY_PARAM: self.api_key}
        return {}, {}

    def _redact(self, text: str) -> str:
        """The key, as typed and as the URL writes it, hidden: an error of the client may quote the URL."""
        if not self.api_key:
            return text
        sent = URL.build(query={"k": self.api_key}).raw_query_string.partition("=")[2]
        forms = {self.api_key, quote(self.api_key), quote(self.api_key, safe=""), quote_plus(self.api_key), sent}
        # The longest first, so that a form holding another one is hidden whole.
        for form in sorted(forms, key=len, reverse=True):
            text = text.replace(form, "***")
        return text

    def _cause(self, err: Exception) -> None:
        # The client's error holds the URL, hence the key: it is not kept as the cause of ours.
        return None
