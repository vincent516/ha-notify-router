"""Notification Router: groups, quiet hours and presence-aware delivery."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import CHANNELS, DOMAIN, PRIORITIES, QUIET_BEHAVIORS, STORAGE_KEY, STORAGE_VERSION
from .router import async_route

SIGNAL = "notify_router_updated"
PLATFORMS = ["sensor"]
EMPTY = {"groups": {}, "phones": {}, "speakers": {}, "sites": {}}


def _ids(s: str) -> list[str]:
    return sorted({g.strip().lower().replace(" ", "_") for g in s.split(",") if g.strip()})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    data = await store.async_load() or {k: dict(v) for k, v in EMPTY.items()}
    data.setdefault("sites", {})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = data

    def ensure_groups(ids):
        for g in ids:
            data["groups"].setdefault(g, {"name": g.replace("_", " ").title()})

    async def save():
        await store.async_save(data)
        async_dispatcher_send(hass, SIGNAL)

    async def send(call: ServiceCall):
        return {"decisions": await async_route(hass, data, entry.options, dict(call.data))}

    async def save_phone(call: ServiceCall):
        d, svc = call.data, call.data["notify_service"].removeprefix("notify.")
        groups = _ids(d["groups"])
        ensure_groups(groups)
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
        ensure_groups(groups)
        data["speakers"][call.data["entity_id"]] = {
            "groups": groups, "site": _ids(call.data["site"])[0] if call.data.get("site") else None}
        await save()

    async def save_site(call: ServiceCall):
        sid = _ids(call.data["site_id"])[0]
        data["sites"][sid] = {"name": call.data.get("name") or sid.replace("_", " ").title(),
                              "zone": call.data["zone"], "tz": call.data.get("time_zone") or None}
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
    reg(DOMAIN, "save_phone", save_phone)
    reg(DOMAIN, "remove_phone", remove_phone)
    reg(DOMAIN, "save_speaker", save_speaker)
    reg(DOMAIN, "remove_speaker", remove_speaker)
    reg(DOMAIN, "save_site", save_site)
    reg(DOMAIN, "remove_site", remove_site)
    reg(DOMAIN, "save_group", save_group)
    reg(DOMAIN, "remove_group", remove_group)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    for s in ("send", "save_phone", "remove_phone", "save_speaker", "remove_speaker",
              "save_group", "remove_group", "save_site", "remove_site"):
        hass.services.async_remove(DOMAIN, s)
    hass.data[DOMAIN].pop(entry.entry_id, None)
    return True
