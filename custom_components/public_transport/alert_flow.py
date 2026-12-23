"""The options of an entry's alert sources: which ones, then the settings of each one ticked, one step each."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .alerts.common import ForbiddenError, SourceError
from .alerts.config import ALERT_KEYS, AlertConfig
from .alerts.ekispert import fetch_lines
from .alerts.navitime import valid_contract
from .alerts.phone import parse_rules
from .const import (
    ALERT_SOURCES,
    CONF_ALERT_INTERVAL,
    CONF_ALERT_SOURCES,
    CONF_EKISPERT_KEY,
    CONF_EKISPERT_LINES,
    CONF_NAVITIME_CID,
    CONF_NAVITIME_HOST,
    CONF_NAVITIME_LINKS,
    CONF_PHONE_APPS,
    CONF_PHONE_DURATION,
    CONF_PHONE_ENTITY,
    CONF_PHONE_WORDS,
    CONF_WATCH,
    DEFAULT_ALERT_INTERVAL,
    DEFAULT_PHONE_DURATION,
    MAX_ALERT_INTERVAL,
    MIN_ALERT_INTERVAL,
    SOURCE_EKISPERT,
    SOURCE_NAVITIME,
    SOURCE_PHONE,
)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
KEY_SOURCES = (SOURCE_EKISPERT, SOURCE_NAVITIME)
# The steps, in the order they are asked, with the source each one belongs to.
STEPS = {
    SOURCE_EKISPERT: "alert_ekispert",
    SOURCE_NAVITIME: "alert_navitime",
    SOURCE_PHONE: "alert_phone",
}


def _number(low: int, high: int, step: int = 1) -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=low, max=high, step=step, mode=NumberSelectorMode.BOX))


def _suggest(value: Any) -> dict[str, Any]:
    return {"suggested_value": value} if value not in (None, "", [], ()) else {}


class AlertOptionsMixin:
    """The alert steps of the options flow of a stop or of a journey: the choice of the sources is a field of the
    first form; each source ticked then asks for its own settings, and the entry is saved at the last step."""

    hass: HomeAssistant
    config_entry: ConfigEntry
    _pending: dict[str, Any]
    _queue: list[str]
    _journey: bool

    def alert_field(self) -> dict[Any, Any]:
        """The field of the first form: the sources, shown with those the entry has (the network's by default; none
        is an empty choice)."""
        current = AlertConfig.from_options(self.config_entry.options).sources
        return {
            vol.Required(CONF_ALERT_SOURCES, default=[s for s in current if s in ALERT_SOURCES]): SelectSelector(
                SelectSelectorConfig(
                    options=list(ALERT_SOURCES),
                    multiple=True,
                    mode=SelectSelectorMode.LIST,
                    translation_key="alert_sources",
                )
            )
        }

    async def alert_continue(self, options: dict[str, Any], chosen: list[str], journey: bool) -> ConfigFlowResult:
        """The other options are valid: the alert options come next, the settings saved before kept as they are."""
        saved = {key: self.config_entry.options[key] for key in ALERT_KEYS if key in self.config_entry.options}
        sources = [s for s in ALERT_SOURCES if s in chosen]
        self._pending = {**options, **saved, CONF_ALERT_SOURCES: sources}
        self._journey = journey
        self._queue = [STEPS[s] for s in STEPS if s in sources]
        if any(s in sources for s in KEY_SOURCES):
            self._queue.append("alert_schedule")
        return await self._alert_next()

    async def _alert_next(self) -> ConfigFlowResult:
        if not self._queue:
            return self.async_create_entry(data=self._pending)
        return await getattr(self, f"async_step_{self._queue.pop(0)}")()

    def _config(self) -> AlertConfig:
        return AlertConfig.from_options(self._pending)

    # ── Ekispert ────────────────────────────────────────────────────────────────────────────────────────────────
    async def async_step_alert_ekispert(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        config = self._config()
        errors: dict[str, str] = {}
        key, chosen = config.ekispert_key, list(config.ekispert_lines)
        if user_input is not None:
            key = (user_input.get(CONF_EKISPERT_KEY) or "").strip()
            chosen = [str(line).strip() for line in user_input.get(CONF_EKISPERT_LINES) or [] if str(line).strip()]
            if not key:
                errors[CONF_EKISPERT_KEY] = "ekispert_key_required"
            elif not chosen:
                errors[CONF_EKISPERT_LINES] = "ekispert_lines_required"
            else:
                self._pending |= {CONF_EKISPERT_KEY: key, CONF_EKISPERT_LINES: chosen}
                return await self._alert_next()
        known: dict[str, str] = {}
        if key:
            # One call, counted in the quota of the key: the lines that have traffic information.
            try:
                known = await fetch_lines(async_get_clientsession(self.hass), key)
            except ForbiddenError:
                errors["base"] = "ekispert_forbidden"
            except SourceError:
                errors["base"] = "ekispert_unavailable"
        options = [SelectOptionDict(value=code, label=f"{name} ({code})") for code, name in known.items()]
        options += [SelectOptionDict(value=code, label=code) for code in chosen if code not in known]
        schema = vol.Schema(
            {
                vol.Required(CONF_EKISPERT_KEY, description=_suggest(key)): PASSWORD,
                vol.Required(CONF_EKISPERT_LINES, default=chosen): SelectSelector(
                    SelectSelectorConfig(
                        options=options, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
            }
        )
        return self.async_show_form(step_id="alert_ekispert", data_schema=schema, errors=errors)

    # ── NAVITIME ────────────────────────────────────────────────────────────────────────────────────────────────
    async def async_step_alert_navitime(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        config = self._config()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = (user_input.get(CONF_NAVITIME_HOST) or "").strip().lower()
            cid = (user_input.get(CONF_NAVITIME_CID) or "").strip()
            links = [str(link).strip() for link in user_input.get(CONF_NAVITIME_LINKS) or [] if str(link).strip()]
            if valid_contract(host, cid, links):
                self._pending |= {CONF_NAVITIME_HOST: host, CONF_NAVITIME_CID: cid, CONF_NAVITIME_LINKS: links}
                return await self._alert_next()
            errors["base"] = "navitime_invalid"
        schema = vol.Schema(
            {
                vol.Required(CONF_NAVITIME_HOST, description=_suggest(config.navitime_host)): TextSelector(),
                vol.Required(CONF_NAVITIME_CID, description=_suggest(config.navitime_cid)): PASSWORD,
                vol.Required(CONF_NAVITIME_LINKS, default=list(config.navitime_links)): TextSelector(
                    TextSelectorConfig(multiple=True)
                ),
            }
        )
        return self.async_show_form(step_id="alert_navitime", data_schema=schema, errors=errors)

    # ── Notifications of the phone ──────────────────────────────────────────────────────────────────────────────
    async def async_step_alert_phone(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        config = self._config()
        errors: dict[str, str] = {}
        if user_input is not None:
            entity = (user_input.get(CONF_PHONE_ENTITY) or "").strip()
            apps = [str(app).strip() for app in user_input.get(CONF_PHONE_APPS) or [] if str(app).strip()]
            words = user_input.get(CONF_PHONE_WORDS) or ""
            if entity and apps and parse_rules(words):
                self._pending |= {
                    CONF_PHONE_ENTITY: entity,
                    CONF_PHONE_APPS: apps,
                    CONF_PHONE_WORDS: words,
                    CONF_PHONE_DURATION: int(user_input.get(CONF_PHONE_DURATION) or DEFAULT_PHONE_DURATION),
                }
                return await self._alert_next()
            errors["base"] = "phone_invalid"
        schema = vol.Schema(
            {
                vol.Required(CONF_PHONE_ENTITY, description=_suggest(config.phone_entity)): EntitySelector(
                    EntitySelectorConfig(domain="sensor")
                ),
                vol.Required(CONF_PHONE_APPS, default=list(config.phone_apps)): TextSelector(
                    TextSelectorConfig(multiple=True)
                ),
                vol.Required(CONF_PHONE_WORDS, description=_suggest(config.phone_words)): TextSelector(
                    TextSelectorConfig(multiline=True)
                ),
                vol.Required(CONF_PHONE_DURATION, default=config.phone_duration): _number(5, 1440, 5),
            }
        )
        return self.async_show_form(step_id="alert_phone", data_schema=schema, errors=errors)

    # ── When the sources that need a key are asked ──────────────────────────────────────────────────────────────
    async def async_step_alert_schedule(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        config = self._config()
        errors: dict[str, str] = {}
        if user_input is not None:
            interval = int(user_input.get(CONF_ALERT_INTERVAL) or DEFAULT_ALERT_INTERVAL)
            watch = {k: v for k, v in (user_input.get(CONF_WATCH) or {}).items() if v not in (None, "", [])}
            start, end = watch.get("start"), watch.get("end")
            if bool(start) != bool(end) or (start and start[:5] == end[:5]):
                errors["base"] = "invalid_watch"
            else:
                self._pending[CONF_ALERT_INTERVAL] = interval
                if self._journey:
                    self._pending[CONF_WATCH] = watch if watch.get("enabled") else {}
                return await self._alert_next()
        fields: dict[Any, Any] = {
            vol.Required(CONF_ALERT_INTERVAL, default=config.interval): _number(
                MIN_ALERT_INTERVAL, MAX_ALERT_INTERVAL, 5
            )
        }
        if self._journey:
            current = dict(config.watch)
            form = vol.Schema(
                {
                    vol.Optional("enabled", default=bool(current.get("enabled"))): BooleanSelector(),
                    vol.Optional("days", description=_suggest(current.get("days"))): SelectSelector(
                        SelectSelectorConfig(options=list("1234567"), multiple=True, translation_key="weekdays")
                    ),
                    vol.Optional("start", description=_suggest(current.get("start"))): TimeSelector(),
                    vol.Optional("end", description=_suggest(current.get("end"))): TimeSelector(),
                }
            )
            fields[vol.Optional(CONF_WATCH)] = section(form, {"collapsed": not current.get("enabled")})
        return self.async_show_form(step_id="alert_schedule", data_schema=vol.Schema(fields), errors=errors)
