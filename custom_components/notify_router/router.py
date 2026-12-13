"""Routing logic."""
from __future__ import annotations

import logging
from datetime import datetime, time
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_DRY_RUN, CONF_QUIET_ENABLED, CONF_VOICE_END, CONF_VOICE_START, DEFAULTS

_LOGGER = logging.getLogger(__name__)

DEFAULT_QB = {"critical": "deliver", "time_sensitive": "deliver", "normal": "silent", "low": "silent"}


def _t(v: str) -> time:
    return time.fromisoformat(v)


def in_window(now: time, start: time, end: time) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def local_now(tz_name: str | None) -> datetime:
    try:
        tz = ZoneInfo(tz_name) if tz_name else dt_util.DEFAULT_TIME_ZONE
    except Exception:  # noqa: BLE001
        tz = dt_util.DEFAULT_TIME_ZONE
    return dt_util.utcnow().astimezone(tz)


def person_near(hass: HomeAssistant, person: str | None, zone: str | None) -> bool:
    """True if no filter applies or the person is in the zone. Fails open."""
    if not zone or not person:
        return True
    zst, pst = hass.states.get(zone), hass.states.get(person)
    if zst is None or pst is None:
        return True
    return person in (zst.attributes.get("persons") or [])


async def async_route(hass: HomeAssistant, store: dict, opts: dict, call: dict) -> list[str]:
    """Deliver a notification. Returns a log of decisions."""
    opts = {**DEFAULTS, **opts}
    prio = call.get("priority", "normal")
    qb = call.get("quiet_behavior") or DEFAULT_QB.get(prio, "silent")
    ch = call.get("channel", "push")
    gid = (call.get("target") or "").removeprefix("notify_")
    site = call.get("site")
    dry = opts[CONF_DRY_RUN]
    log: list[str] = []

    if ch in ("push", "both"):
        for key, ph in store["phones"].items():
            if gid not in ph.get("groups", []):
                continue
            now = local_now(ph.get("tz")).time()
            quiet = opts[CONF_QUIET_ENABLED] and in_window(
                now, _t(ph["start"]), _t(ph["end"]))
            if not person_near(hass, ph.get("person"), site):
                log.append(f"{key}: away")
                continue
            mode = qb if quiet else "deliver"
            if mode == "drop":
                log.append(f"{key}: dropped (quiet)")
                continue
            push: dict = {}
            if mode == "silent":
                push["interruption-level"] = "passive"
            elif prio == "time_sensitive":
                push["interruption-level"] = "time-sensitive"
            elif prio == "critical":
                push["interruption-level"] = "critical"
                push["sound"] = {"name": "default", "critical": 1, "volume": 1.0}
            data = {"push": push, **(call.get("data") or {})}
            if call.get("tag"):
                data["tag"] = call["tag"]
            log.append(f"{key}: {mode}")
            if not dry:
                await hass.services.async_call(
                    "notify", ph["notify_service"],
                    {"title": call.get("title"), "message": call["message"], "data": data},
                    blocking=False)

    if ch in ("voice", "both"):
        spk = [e for e, s in store["speakers"].items() if gid in s.get("groups", [])]
        now = local_now(None).time()
        quiet = opts[CONF_QUIET_ENABLED] and in_window(
            now, _t(opts[CONF_VOICE_START]), _t(opts[CONF_VOICE_END]))
        speak = (not quiet) or qb == "deliver"
        log.append(f"voice {len(spk)} speaker(s): {'deliver' if speak else 'drop'}")
        if speak and spk and not dry:
            await hass.services.async_call(
                "notify", "send_message", {"message": call["message"]},
                target={"entity_id": spk}, blocking=False)
    if not log:
        log.append(f"no recipients in group '{gid}'")
    _LOGGER.info("notify_router %s: %s", gid, "; ".join(log))
    return log
