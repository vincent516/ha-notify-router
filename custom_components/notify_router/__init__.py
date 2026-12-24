"""Notification Router: groups, quiet hours and presence-aware delivery."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (CHANNELS, CONF_ACTIVITY_CHARS, CONF_ACTIVITY_LIMIT, CONF_ACTIVITY_SHOWN,
                    CONF_DRY_RUN, CONF_IF_NOBODY, CONF_NIGHT_END, CONF_NIGHT_START,
                    CONF_PHONE_END, CONF_PHONE_START, CONF_PRESENCE_MINUTES, CONF_QB_CRITICAL,
                    CONF_QB_NORMAL, CONF_QB_TIME_SENSITIVE, CONF_QUIET_ENABLED, CONF_TZ_LOOKUP, CONF_VOICE_END,
                    CONF_VOICE_START, DEFAULT_PLATFORM, DEFAULTS, DOMAIN, IF_NOBODY,
                    PLATFORMS as PHONE_PLATFORMS, PRIORITIES, QUIET_BEHAVIORS, STORAGE_KEY, STORAGE_VERSION)
from homeassistant.util import dt as dt_util

from .router import async_route, async_time_zones, record_activity

SIGNAL = "notify_router_updated"
PLATFORMS = ["sensor"]
PANEL_URL = "notify-router"
VERSION = "0.13.1"


def _time(v):
    cv.time(v)
    return str(v) if len(str(v)) > 5 else f"{v}:00"


_quiet = vol.In(QUIET_BEHAVIORS)
_mins = vol.All(vol.Coerce(int), vol.Range(min=1, max=1440))
OPTION_VALIDATORS = {
    CONF_QUIET_ENABLED: bool, CONF_DRY_RUN: bool, CONF_TZ_LOOKUP: bool,
    CONF_VOICE_START: _time, CONF_VOICE_END: _time,
    CONF_QB_CRITICAL: _quiet, CONF_QB_TIME_SENSITIVE: _quiet, CONF_QB_NORMAL: _quiet,
    CONF_PHONE_START: _time, CONF_PHONE_END: _time,
    CONF_PRESENCE_MINUTES: _mins, CONF_IF_NOBODY: vol.In(IF_NOBODY),
    CONF_NIGHT_START: _time, CONF_NIGHT_END: _time,
    CONF_ACTIVITY_LIMIT: vol.All(vol.Coerce(int), vol.Range(min=1, max=1000)),
    CONF_ACTIVITY_SHOWN: vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
    CONF_ACTIVITY_CHARS: vol.All(vol.Coerce(int), vol.Range(min=20, max=1000)),
}


@websocket_api.websocket_command({
    vol.Required("type"): "notify_router/set_options",
    **{vol.Optional(k): v for k, v in OPTION_VALIDATORS.items()},
})
@websocket_api.require_admin
@callback
def ws_set_options(hass, connection, msg):
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Notification Router is not set up")
        return
    opts = {**DEFAULTS, **entries[0].options, **{k: msg[k] for k in DEFAULTS if k in msg}}
    hass.config_entries.async_update_entry(entries[0], options=opts)
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "notify_router/time_zones"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_time_zones(hass, connection, msg):
    """The time zone detected for each mobile device right now, and its default."""
    entries = hass.config_entries.async_entries(DOMAIN)
    data = hass.data.get(DOMAIN, {}).get(entries[0].entry_id) if entries else None
    if data is None:
        connection.send_error(msg["id"], "not_loaded", "Notification Router is not set up")
        return
    connection.send_result(msg["id"], await async_time_zones(hass, data, dict(entries[0].options)))


EMPTY = {"groups": {}, "phones": {}, "speakers": {}, "sites": {}}


def _ids(s: str) -> list[str]:
    return sorted({g.strip().lower().replace(" ", "_") for g in s.split(",") if g.strip()})


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Must be a coroutine: Home Assistant only saves the entry after calling it."""
    async_dispatcher_send(hass, SIGNAL)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    data = await store.async_load() or {k: dict(v) for k, v in EMPTY.items()}
    data.setdefault("sites", {})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = data
    if not hass.data[DOMAIN].get("_panel"):
        websocket_api.async_register_command(hass, ws_set_options)
        websocket_api.async_register_command(hass, ws_time_zones)
        await hass.http.async_register_static_paths([StaticPathConfig(
            "/notify_router_static/panel.js",
            str(Path(__file__).parent / "frontend" / "panel.js"), False)])
        hass.data[DOMAIN]["_panel"] = True
    await panel_custom.async_register_panel(
        hass, webcomponent_name="notify-router-panel", frontend_url_path=PANEL_URL,
        module_url=f"/notify_router_static/panel.js?v={VERSION}", sidebar_title="Notification Router",
        sidebar_icon="mdi:bell-cog", require_admin=True, config={})
    entry.async_on_unload(entry.add_update_listener(_options_updated))

    def require_groups(ids):
        """Groups are created on the settings page (or save_group); never implicitly."""
        unknown = [g for g in ids if g not in data["groups"]]
        if unknown:
            raise ServiceValidationError(
                f"Unknown group(s): {', '.join(unknown)}. Existing groups: "
                f"{', '.join(data['groups']) or 'none (create one first)'}")

    def opts():
        return {**DEFAULTS, **entry.options}

    async def save():
        await store.async_save(data)
        async_dispatcher_send(hass, SIGNAL)

    async def send(call: ServiceCall):
        gid = (call.data.get("target") or "").removeprefix("notify_")
        if gid not in data["groups"]:
            raise ServiceValidationError(
                f"Unknown group '{gid}'. Existing groups: {', '.join(data['groups']) or 'none'}")
        o = opts()
        decisions = await async_route(hass, data, o, dict(call.data))
        record_activity(data, dict(call.data), decisions, o[CONF_DRY_RUN], dt_util.utcnow().isoformat(),
                        o[CONF_ACTIVITY_LIMIT], o[CONF_ACTIVITY_CHARS])
        await save()
        return {"decisions": decisions}

    async def clear_activity(call: ServiceCall):
        data["activity"] = []
        await save()

    async def save_phone(call: ServiceCall):
        d, svc = call.data, call.data["notify_service"].removeprefix("notify.")
        groups = _ids(d["groups"])
        require_groups(groups)
        platform = d.get("platform") or DEFAULT_PLATFORM
        if platform not in PHONE_PLATFORMS:
            raise ServiceValidationError(f"Unknown platform '{platform}'. Use one of: {', '.join(PHONE_PLATFORMS)}")
        o = opts()
        data["phones"][svc] = {
            "notify_service": svc, "name": d.get("name") or svc, "groups": groups,
            "start": d.get("quiet_start") or o[CONF_PHONE_START], "end": d.get("quiet_end") or o[CONF_PHONE_END],
            "tz": d.get("time_zone") or None, "person": d.get("person"),
            "trackers": cv.ensure_list(d.get("tracker") or []), "platform": platform}
        await save()

    async def remove_phone(call: ServiceCall):
        data["phones"].pop(call.data["notify_service"].removeprefix("notify."), None)
        await save()

    async def save_speaker(call: ServiceCall):
        groups = _ids(call.data["groups"])
        require_groups(groups)
        data["speakers"][call.data["entity_id"]] = {
            "groups": groups, "site": _ids(call.data["site"])[0] if call.data.get("site") else None}
        await save()

    async def save_site(call: ServiceCall):
        sid = _ids(call.data["site_id"])[0]
        old = data["sites"].get(sid, {})
        vs, ve = call.data.get("voice_quiet_start"), call.data.get("voice_quiet_end")
        if bool(vs) != bool(ve):  # validate before touching the stored site
            raise ServiceValidationError("Set both voice_quiet_start and voice_quiet_end, or neither")
        if vs and ve:
            vs, ve = _time(vs), _time(ve)
        data["sites"][sid] = {"name": call.data.get("name") or sid.replace("_", " ").title(),
                              "zone": call.data["zone"], "tz": call.data.get("time_zone") or None}
        if call.data.get("presence_entities"):
            data["sites"][sid]["presence_entities"] = list(call.data["presence_entities"])
            if call.data.get("presence_minutes"):
                data["sites"][sid]["presence_minutes"] = int(call.data["presence_minutes"])
        if call.data.get("notify_radius_miles"):
            data["sites"][sid]["notify_radius_m"] = round(float(call.data["notify_radius_miles"]) * 1609.344)
        if call.data.get("presence_devices"):
            data["sites"][sid]["presence_devices"] = list(call.data["presence_devices"])
        if vs and ve:
            data["sites"][sid]["voice_quiet_start"], data["sites"][sid]["voice_quiet_end"] = vs, ve
        if old.get("voice_suspended_until"):
            data["sites"][sid]["voice_suspended_until"] = old["voice_suspended_until"]
        await save()

    async def suspend_voice(call: ServiceCall):
        sid = _ids(call.data["site_id"])[0]
        if sid not in data["sites"]:
            raise ServiceValidationError(f"Unknown site '{sid}'")
        minutes = call.data.get("minutes")
        data["sites"][sid]["voice_suspended_until"] = (
            (dt_util.utcnow() + timedelta(minutes=minutes)).isoformat() if minutes else "indefinite")
        await save()

    async def resume_voice(call: ServiceCall):
        sid = _ids(call.data["site_id"])[0]
        data["sites"].get(sid, {}).pop("voice_suspended_until", None)
        await save()

    async def remove_site(call: ServiceCall):
        sid = _ids(call.data["site_id"])[0]
        data["sites"].pop(sid, None)
        for sp in data["speakers"].values():
            if sp.get("site") == sid:
                sp["site"] = None
        await save()

    async def remove_speaker(call: ServiceCall):
        data["speakers"].pop(call.data["entity_id"], None)
        await save()

    async def save_group(call: ServiceCall):
        gid = _ids(call.data["group_id"])[0]
        data["groups"][gid] = {"name": call.data.get("name") or gid.replace("_", " ").title()}
        await save()

    async def remove_group(call: ServiceCall):
        gid = _ids(call.data["group_id"])[0]
        data["groups"].pop(gid, None)
        for m in (*data["phones"].values(), *data["speakers"].values()):
            m["groups"] = [g for g in m["groups"] if g != gid]
        await save()

    reg = hass.services.async_register
    reg(DOMAIN, "send", send, schema=vol.Schema({
        vol.Required("message"): cv.string, vol.Optional("title"): cv.string,
        vol.Optional("target", default=""): cv.string,
        vol.Optional("priority", default="normal"): vol.In(PRIORITIES),
        vol.Optional("channel", default="push"): vol.In(CHANNELS),
        vol.Optional("site", default=[]): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("if_nobody_there"): vol.In(IF_NOBODY),
        vol.Optional("escalate_at_night", default=False): cv.boolean,
        vol.Optional("quiet_behavior"): vol.In(QUIET_BEHAVIORS),
        vol.Optional("tag"): cv.string, vol.Optional("data"): dict,
    }), supports_response=SupportsResponse.OPTIONAL)
    reg(DOMAIN, "clear_activity", clear_activity)
    reg(DOMAIN, "save_phone", save_phone)
    reg(DOMAIN, "remove_phone", remove_phone)
    reg(DOMAIN, "save_speaker", save_speaker)
    reg(DOMAIN, "remove_speaker", remove_speaker)
    reg(DOMAIN, "save_site", save_site)
    reg(DOMAIN, "remove_site", remove_site)
    reg(DOMAIN, "suspend_voice", suspend_voice)
    reg(DOMAIN, "resume_voice", resume_voice)
    reg(DOMAIN, "save_group", save_group)
    reg(DOMAIN, "remove_group", remove_group)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL_URL)
    await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    for s in ("send", "save_phone", "remove_phone", "save_speaker", "remove_speaker",
              "save_group", "remove_group", "save_site", "remove_site", "suspend_voice", "resume_voice", "clear_activity"):
        hass.services.async_remove(DOMAIN, s)
    hass.data[DOMAIN].pop(entry.entry_id, None)
    return True
