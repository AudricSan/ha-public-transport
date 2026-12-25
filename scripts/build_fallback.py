"""Makes, on a PC, the fallback zip of a company that is read page by page.

Home Assistant reads the timetable pages of such a company (JR East, Seibu, Osaka Metro, the Kobe subway, ...) itself. A
fallback zip is made here from page files read on this PC and copied by hand into Home Assistant's cache folder
(`/config/.storage/public_transport/`): the integration uses it only when the pages it reads itself do not give a
timetable (a site that refuses its requests, say), and never writes, renames or deletes it.

    python scripts/build_fallback.py <provider id> --pages <folder of page files> --out <folder>
        [--network <json file>] [--read]

- The page files are those the provider keeps: `<code>_<direction>.json`, each `{"at", "revision", "rows"}`.
- The zip is made by the provider's own code, the one Home Assistant uses (`StationPagesProvider.make_zip`), and written
  with its description as `<slug>.fallback.zip` and `<slug>.fallback.json` into `--out`.
- `--network` is the JSON of the network the entries give (default: the first network of the provider).
- `--read` first reads, from the company's site, the pages of the whole network that are missing into `--pages`, as
  Home Assistant does: one request at a time, `request_interval` apart, stopping at the first refusal (403 or 429).
  Without it nothing is read and no network is used.

It needs the project's environment (Home Assistant installed); on Windows, a folder with small `fcntl` and `resource`
stand-ins on the PYTHONPATH, as for the tests:

    PYTHONPATH=<folder of the stand-ins> .venv/Scripts/python scripts/build_fallback.py ...
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from custom_components.public_transport.providers import (  # noqa: E402
    PROVIDERS,
    ProviderError,
    station_pages,
)
from custom_components.public_transport.providers.station_pages import StationPagesProvider, _Store  # noqa: E402


def make_provider(
    provider_id: str, out: Path, network_file: Path | None, session: object = None
) -> StationPagesProvider:
    """The provider of a company read from pages, with its files in `out` (no session: nothing is read from the site)."""
    cls = PROVIDERS.get(provider_id)
    if cls is None or not issubclass(cls, StationPagesProvider):
        names = sorted(name for name, found in PROVIDERS.items() if issubclass(found, StationPagesProvider))
        raise SystemExit(f"{provider_id!r} is not a company read from pages (known: {', '.join(names)})")
    network = json.loads(network_file.read_text(encoding="utf-8")) if network_file else cls.networks[0].as_dict()
    provider = cls(session, None, network=network, cache_dir=out)  # type: ignore[arg-type]
    assert isinstance(provider, StationPagesProvider)
    return provider


def _count(data: bytes, name: str) -> int:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        member = next((n for n in archive.namelist() if n.rsplit("/", 1)[-1] == name), None)
        if member is None:
            return 0
        with archive.open(member) as raw:
            return max(0, sum(1 for _ in csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig"))) - 1)


def build(provider: StationPagesProvider, store: _Store, now: float) -> dict[str, object]:
    """Make the fallback zip of the pages in `store` and write it with its description; the description is returned."""
    store.load()
    pages = store.usable(now)
    if not pages:
        raise SystemExit(
            f"no usable page in {store.folder} (a page file is `<code>_<direction>.json`, newer than 30 days)"
        )
    data = provider.make_zip(pages, now)
    path, meta_path = provider._fallback_paths()  # noqa: SLF001 — the same place Home Assistant looks in
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(path)
    meta: dict[str, object] = {
        "provider": provider.id,
        "url": provider.feed.gtfs_url,
        "build": provider.build_version,
        "built": now,
        "pages": len(pages),
        "revision": max((page.revision for page in pages.values()), default=""),
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"{path}: {_count(data, 'trips.txt')} trips, {_count(data, 'stops.txt')} stops, {len(pages)} pages "
        f"(revision {meta['revision'] or 'unknown'})"
    )
    return meta


async def read_network(provider: StationPagesProvider, store: _Store) -> None:
    """Read the pages of the whole network that are missing into the store, with the provider's own reader, until
    nothing is left to read or the site refuses."""
    provider.whole_network = True
    provider._store = lambda: store  # type: ignore[method-assign]  # noqa: SLF001 — the pages folder is `--pages`
    store.load()
    while True:
        before = (len(store.pages), len(station_pages._FAILED))  # noqa: SLF001
        try:
            await provider._read(store, False)  # noqa: SLF001
        except ProviderError as err:
            print(f"Reading stopped: {err}")
            return
        if not provider._network_todo(store, station_pages._wall()):  # noqa: SLF001
            return
        if before == (len(store.pages), len(station_pages._FAILED)):  # noqa: SLF001
            return
        print(f"{len(store.pages)} pages read so far")


async def run(args: argparse.Namespace, now: float) -> None:
    import aiohttp  # noqa: PLC0415 — only to read

    store = _Store(args.pages)
    if args.read:
        async with aiohttp.ClientSession() as session:
            provider = make_provider(args.provider, args.out, args.network, session)
            await read_network(provider, store)
    build(make_provider(args.provider, args.out, args.network), store, now)


def main(argv: list[str] | None = None, now: float | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the fallback zip of a company read page by page.")
    parser.add_argument("provider", help="the provider's id, e.g. seibu or jreast")
    parser.add_argument("--pages", type=Path, required=True, help="the folder of page files")
    parser.add_argument("--out", type=Path, required=True, help="the folder the zip and its description go to")
    parser.add_argument("--network", type=Path, help="JSON of the network the entries give (default: the first one)")
    parser.add_argument("--read", action="store_true", help="read the missing pages of the whole network first")
    args = parser.parse_args(argv)
    asyncio.run(run(args, time.time() if now is None else now))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
