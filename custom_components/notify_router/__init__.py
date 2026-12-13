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

from .const import CHANNELS, DEFAULTS, DOMAIN, PRIORITIES, QUIET_BEHAVIORS, STORAGE_KEY, STORAGE_VERSION
from homeassistant.util import dt as dt_util

from .router import async_route, record_activity

SIGNAL = "notify_router_updated"
PLATFORMS = ["sensor"]
PANEL_URL = "notify-router"
VERSION = "0.7.0"


@websocket_api.websocket_command({
    vol.Required("type"): "notify_router/set_options",
    vol.Required("quiet_enabled"): bool, vol.Required("dry_run"): bool,
    vol.Required("voice_quiet_start"): cv.string, vol.Required("voice_quiet_end"): cv.string,
})
@websocket_api.require_admin
@callback
def ws_set_options(hass, connection, msg):
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Notification Router is not set up")
        return
    opts = {k: msg[k] for k in DEFAULTS}
    hass.config_entries.async_update_entry(entries[0], options=opts)
    connection.send_result(msg["id"])

EMPTY = {"groups": {}, "phones": {}, "speakers": {}, "sites": {}}


def _ids(s: str) -> list[str]:
    return sorted({g.strip().lower().replace(" ", "_") for g in s.split(",") if g.strip()})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    data = await store.async_load() or {k: dict(v) for k, v in EMPTY.items()}
    data.setdefault("sites", {})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = data
    if not hass.data[DOMAIN].get("_panel"):
        websocket_api.async_register_command(hass, ws_set_options)
        await hass.http.async_register_static_paths([StaticPathConfig(
            "/notify_router_static/panel.js",
            str(Path(__file__).parent / "frontend" / "panel.js"), False)])
        hass.data[DOMAIN]["_panel"] = True
    await panel_custom.async_register_panel(
        hass, webcomponent_name="notify-router-panel", frontend_url_path=PANEL_URL,
        module_url=f"/notify_router_static/panel.js?v={VERSION}", sidebar_title="Notification Router",
        sidebar_icon="mdi:bell-cog", require_admin=True, config={})
    entry.async_on_unload(entry.add_update_listener(lambda h, e: async_dispatcher_send(h, SIGNAL)))

    def require_groups(ids):
        """Groups are created on the settings page (or save_group); never implicitly."""
        unknown = [g for g in ids if g not in data["groups"]]
        if unknown:
            raise ServiceValidationError(
                f"Unknown group(s): {', '.join(unknown)}. Existing groups: "
                f"{', '.join(data['groups']) or 'none (create one first)'}")

    async def save():
        await store.async_save(data)
        async_dispatcher_send(hass, SIGNAL)

    async def send(call: ServiceCall):
        gid = (call.data.get("target") or "").removeprefix("notify_")
        if gid not in data["groups"]:
            raise ServiceValidationError(
                f"Unknown group '{gid}'. Existing groups: {', '.join(data['groups']) or 'none'}")
        decisions = await async_route(hass, data, entry.options, dict(call.data))
        record_activity(data, dict(call.data), decisions,
                        {**DEFAULTS, **entry.options}["dry_run"], dt_util.utcnow().isoformat())
        await save()
        return {"decisions": decisions}

    async def clear_activity(call: ServiceCall):
        data["activity"] = []
        await save()

    async def save_phone(call: ServiceCall):
        d, svc = call.data, call.data["notify_service"].removeprefix("notify.")
        groups = _ids(d["groups"])
        require_groups(groups)
        data["phones"][svc] = {
            "notify_service": svc, "name": d.get("name") or svc, "groups": groups,
            "start": d.get("quiet_start", "22:00:00"), "end": d.get("quiet_end", "08:00:00"),
            "tz": d.get("time_zone") or None, "person": d.get("person")}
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
        vol.Optional("if_nobody_there", default="drop"): vol.In(["drop", "everyone"]),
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
