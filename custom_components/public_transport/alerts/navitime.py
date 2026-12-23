"""NAVITIME traffic information (`operation_train`), on a direct contract.

It is not on RapidAPI: the option « traffic information » is sold on quote. The signature of the requests is not
published, so only the access limited by IP address, which asks for none, can be used: the host and the client id are
those of the contract, and no key is sent.
"""

from __future__ import annotations

import re
from typing import Any

import aiohttp

from ..const import SOURCE_NAMES, SOURCE_NAVITIME
from ..providers.base import Alert
from .common import NORMAL, as_list, closes, parse_time, request_json, text_of

LABEL = "NAVITIME"
FORBIDDEN = (
    "NAVITIME refused the request: the access must be limited by IP address (no signature can be used), and this "
    "address must be the one of the contract"
)
HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LINK = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")


def valid_contract(host: str, client_id: str, links: list[str]) -> bool:
    """A plain host name (no scheme, path, port or credentials), the client id and the link ids, all as the address
    of the request is made from them."""
    return bool(HOST.match(host) and CLIENT_ID.match(client_id) and links and all(LINK.match(link) for link in links))


def parse_items(data: Any) -> list[Alert]:
    """The alerts of an answer: the last announcement of each thread (`thread_id`), unless it says the service is back
    to normal, which closes the alert."""
    last: dict[str, tuple[Any, dict[str, Any]]] = {}
    for item in as_list(data.get("items") if isinstance(data, dict) else None):
        if not isinstance(item, dict):
            continue
        thread = text_of(item.get("thread_id"))
        stamp = parse_time(item.get("date"))
        order = stamp.timestamp() if stamp else 0.0
        # An announcement of the same time as the one kept is the later in the answer.
        if thread and (thread not in last or order >= last[thread][0]):
            last[thread] = (order, item)
    found: list[Alert] = []
    for thread, (_, item) in last.items():
        summary, detail, condition = (text_of(item.get(k)) for k in ("summary", "detail", "condition"))
        if closes(condition, words=NORMAL):
            continue
        found.append(
            Alert(
                id=f"{SOURCE_NAVITIME}:{thread}",
                title=summary or condition or thread,
                description=detail,
                level=2,
                start=parse_time(item.get("date")),
                source=SOURCE_NAMES[SOURCE_NAVITIME],
            )
        )
    return found


async def fetch_link(session: aiohttp.ClientSession, host: str, client_id: str, link: str) -> list[Alert]:
    """The announcements on one line (a link id of NAVITIME)."""
    data = await request_json(
        session,
        f"https://{host}/{client_id}/v1/operation_train/link",
        label=LABEL,
        secrets=(client_id,),
        forbidden=FORBIDDEN,
        params={"link": link},
    )
    return parse_items(data)
