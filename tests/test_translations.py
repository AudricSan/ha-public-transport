"""Every translation has exactly the keys and placeholders of the English one."""

import json
import re
from pathlib import Path

import pytest

TRANSLATIONS = Path(__file__).parents[1] / "custom_components" / "public_transport" / "translations"
PLACEHOLDER = re.compile(r"\{\w+\}")
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
LATIN = re.compile(r"[A-Za-z]")
# Proper names, brands, codes and units that stay in Latin letters in the Cyrillic text.
LATIN_IN_CYRILLIC = re.compile(
    r"Home Assistant|Public Transport|API key|API|STAR|P\+R|TCL|CTS|ODPT|Toei|Seibu|seibu\.ekitan\.com"
    r"|GTFS \(world\)|Mobility Database|mobilitydatabase\.org|SNCB|GTFS-RT|GTFS-JP|PRIM|Subway open data|CC BY"
    r"|JR East|Osaka Metro|timetables\.jreast\.co\.jp|kensaku\.osakametro\.co\.jp|kotsu\.city\.kobe\.lg\.jp"
    r"|Île-de-France Mobilités|login:password"
    r"|Ekispert|NAVITIME|Android|HTTP|RapidAPI|Last notification|package|JR|IP|ID"
    r"|transport\.data\.gouv\.fr|data\.grandlyon\.com|\{\w+\}"
    r"|GTFS|URL|zip|protobuf|JSON|https?://"
)


def _load(lang: str) -> dict:
    return json.loads((TRANSLATIONS / f"{lang}.json").read_text(encoding="utf-8"))


def _keys(data: dict, prefix: str = "") -> set[str]:
    keys = set()
    for key, value in data.items():
        keys.add(prefix + key)
        if isinstance(value, dict):
            keys |= _keys(value, f"{prefix}{key}.")
    return keys


def _strings(data: dict, prefix: str = "") -> dict[str, str]:
    strings = {}
    for key, value in data.items():
        if isinstance(value, dict):
            strings |= _strings(value, f"{prefix}{key}.")
        else:
            strings[prefix + key] = value
    return strings


LANGUAGES = [
    "fr",
    "de",
    "es",
    "sr",
    "sr-Latn",
    "it",
    "nl",
    "pt",
    "pt-BR",
    "pl",
    "ro",
    "da",
    "sv",
    "bg",
    "ru",
    "uk",
    "hu",
    "sk",
    "cs",
    "sl",
    "lv",
    "el",
]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_translation_keys_match_english(lang: str) -> None:
    """The translation exists and has the same keys and placeholders as en.json, with no empty text."""
    english = _load("en")
    other = _load(lang)
    assert _keys(other) == _keys(english)
    english_strings = _strings(english)
    for path, text in _strings(other).items():
        assert text.strip(), path
        assert sorted(PLACEHOLDER.findall(text)) == sorted(PLACEHOLDER.findall(english_strings[path])), path


def test_the_texts_of_the_journeys_are_there() -> None:
    """The steps, errors, abort, options and entities of the journeys, as the config flow and the sensors name them."""
    keys = _keys(_load("en"))
    steps = ("scope", "journey", "origin_search", "origin", "destination_search", "destination")
    wanted = {f"config.step.{step}.{field}" for step in steps for field in ("title", "description")}
    wanted |= {"config.step.scope.menu_options.station", "config.step.scope.menu_options.journey"}
    wanted |= {"config.step.journey.data.companies", "config.step.origin.data.station"}
    wanted |= {"config.step.destination.data.station", "config.step.destination_search.data.query"}
    wanted |= {f"config.error.{error}" for error in ("no_company_selected", "same_station", "no_journey")}
    wanted |= {"config.abort.journey_configured", "options.step.journey.title", "options.step.journey.sections.pause"}
    wanted |= {f"options.step.journey.data.{field}" for field in ("scan_interval", "max_departures", "api_key")}
    wanted |= {"entity.sensor.next_journey.name", "entity.sensor.journey_arrival.name"}
    assert wanted <= keys, sorted(wanted - keys)
    # The arrival is asked for from a named departure.
    strings = _strings(_load("en"))
    assert "{origin}" in strings["config.step.destination_search.description"]
    assert "{origin}" in strings["config.step.destination.description"]


def test_the_texts_of_the_alert_sources_are_there() -> None:
    """The choice of the sources, one step for each, and their errors, in the options of a stop and of a journey."""
    keys = _keys(_load("en"))
    wanted = {f"options.step.{step}.{part}" for step in ("init", "journey") for part in ("data.alert_sources",)}
    wanted |= {f"options.step.{step}.data_description.alert_sources" for step in ("init", "journey")}
    steps = ("alert_ekispert", "alert_navitime", "alert_phone", "alert_schedule")
    wanted |= {f"options.step.{step}.{part}" for step in steps for part in ("title", "description")}
    wanted |= {"options.step.alert_schedule.sections.watch.name", "options.step.alert_schedule.data.alert_interval"}
    wanted |= {f"options.error.{error}" for error in ("ekispert_forbidden", "navitime_invalid")}
    wanted |= {f"selector.alert_sources.options.{source}" for source in ("network", "ekispert", "navitime", "phone")}
    assert wanted <= keys, sorted(wanted - keys)


@pytest.mark.parametrize("lang", ["en", *LANGUAGES])
def test_the_alert_texts_say_what_the_sources_cannot(lang: str) -> None:
    """The Ekispert help gives the delays from which it broadcasts, and the 403 says the key is paid; no text
    claims the traffic is normal."""
    strings = _strings(_load(lang))
    ekispert = strings["options.step.alert_ekispert.description"]
    assert "Ekispert" in ekispert and "15" in ekispert and "30" in ekispert
    assert "403" in strings["options.error.ekispert_forbidden"]
    assert "平常運転" in strings["options.step.alert_phone.description"]


@pytest.mark.parametrize("lang", ["en", *LANGUAGES])
def test_the_key_texts_name_both_japanese_providers(lang: str) -> None:
    """ODPT needs its key (Toei apart) and GTFS-JP none: the first step, the operators and the journeys say both."""
    strings = _strings(_load(lang))
    for path in (
        "config.step.user.description",
        "config.step.operator.description",
        "config.step.journey.description",
        "config.step.user.data_description.api_key",
    ):
        assert "ODPT" in strings[path] and "GTFS-JP" in strings[path], path
    # The label that marks the operators needing the key is the one of the form.
    assert "(API key)" in strings["config.step.journey.description"]


@pytest.mark.parametrize("lang", ["en", *LANGUAGES])
def test_the_texts_of_the_steps_say_the_city_subways_need_no_key(lang: str) -> None:
    """The first step, the operators, the journey's companies and the key's field name the Subway open data, which
    works with no key (the cities' open data, under CC BY)."""
    strings = _strings(_load(lang))
    for path in (
        "config.step.user.description",
        "config.step.operator.description",
        "config.step.journey.description",
        "config.step.user.data_description.api_key",
    ):
        assert "Subway open data" in strings[path], path
    for path in ("config.step.operator.description", "config.step.journey.description"):
        assert "CC BY" in strings[path], path


def test_every_translation_file_is_tested() -> None:
    """No translation file is left out of the parity test."""
    assert sorted(p.stem for p in TRANSLATIONS.glob("*.json")) == sorted(["en", *LANGUAGES])


def test_serbian_stays_in_one_script() -> None:
    """sr is Cyrillic and sr-Latn is Latin, apart from names, brands and codes."""
    for path, text in _strings(_load("sr")).items():
        assert not LATIN.search(LATIN_IN_CYRILLIC.sub("", text)), path
    for path, text in _strings(_load("sr-Latn")).items():
        assert not CYRILLIC.search(text), path


def test_readme_features_name_every_language() -> None:
    """The README feature list names every language the integration and the card ship."""
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    features = readme.split("## Features", 1)[1].split("\n## ", 1)[0]
    names = [
        "English",
        "French",
        "German",
        "Spanish",
        "Serbian",
        "Cyrillic",
        "Latin",
        "Italian",
        "Dutch",
        "Portuguese",
        "Polish",
        "Romanian",
        "Danish",
        "Swedish",
        "Bulgarian",
        "Russian",
        "Ukrainian",
        "Hungarian",
        "Slovak",
        "Czech",
        "Slovenian",
        "Latvian",
        "Greek",
    ]
    for name in names:
        assert name in features, name
