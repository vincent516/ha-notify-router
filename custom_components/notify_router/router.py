"""Routing logic."""
from __future__ import annotations

import logging
import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_DRY_RUN, CONF_QUIET_ENABLED, CONF_VOICE_END, CONF_VOICE_START, DEFAULTS

_LOGGER = logging.getLogger(__name__)

DEFAULT_QB = {"critical": "deliver", "time_sensitive": "deliver", "normal": "silent"}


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


def _zone_persons(hass: HomeAssistant, zone: str) -> list[str] | None:
    st = hass.states.get(zone)
    if st is None:
        return None
    return list(st.attributes.get("persons") or [])


def resolve_sites(store: dict, ids: list[str]) -> list[dict]:
    """Site ids (or bare zone entity ids) to site dicts."""
    out = []
    for s in ids:
        if s in store.get("sites", {}):
            out.append(store["sites"][s] | {"id": s})
        elif s.startswith("zone."):
            out.append({"id": s, "zone": s, "tz": None})
    return out


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def person_within_radius(hass: HomeAssistant, person: str, site: dict) -> bool:
    """True if the person is within the site's notify radius of its zone center."""
    radius = site.get("notify_radius_m")
    if not radius:
        return False
    pst, zst = hass.states.get(person), hass.states.get(site["zone"])
    if pst is None or zst is None:
        return False
    try:
        d = distance_m(float(pst.attributes["latitude"]), float(pst.attributes["longitude"]),
                       float(zst.attributes["latitude"]), float(zst.attributes["longitude"]))
    except (KeyError, TypeError, ValueError):
        return False
    return d <= radius


def person_near(hass: HomeAssistant, person: str | None, sites: list[dict]) -> bool:
    """True if no filter applies, or the person is in a site zone or within its
    notify radius. Fails open."""
    if not sites or not person:
        return True
    known = [p for p in (_zone_persons(hass, s["zone"]) for s in sites) if p is not None]
    if not known:
        return True
    if any(person in p for p in known):
        return True
    return any(person_within_radius(hass, person, s) for s in sites)


def voice_suspended(site: dict | None, now: datetime | None = None) -> bool:
    """True while a site's voice announcements are suspended."""
    until = (site or {}).get("voice_suspended_until")
    if not until:
        return False
    if until == "indefinite":
        return True
    try:
        end = datetime.fromisoformat(until)
    except ValueError:
        return False
    return (now or dt_util.utcnow()) < end


DEFAULT_PRESENCE_MINUTES = 30


def sensor_presence(hass: HomeAssistant, site: dict, now: datetime | None = None) -> bool:
    """True if any presence sensor of the site is on, or changed recently."""
    minutes = site.get("presence_minutes") or DEFAULT_PRESENCE_MINUTES
    now = now or dt_util.utcnow()
    for ent in site.get("presence_entities") or []:
        st = hass.states.get(ent)
        if st is None or st.state in ("unavailable", "unknown"):
            continue
        if st.state == "on":
            return True
        changed = getattr(st, "last_changed", None)
        if changed is not None and (now - changed).total_seconds() <= minutes * 60:
            return True
    return False


def device_presence(hass: HomeAssistant, site: dict) -> bool:
    """True if a device tracker (mobile app, iCloud3, ...) is in the site's zone."""
    trackers = site.get("presence_devices") or []
    if not trackers:
        return False
    zone = site["zone"]
    names = {zone.split(".", 1)[-1].lower()}
    zst = hass.states.get(zone)
    if zst is not None and zst.attributes.get("friendly_name"):
        names.add(str(zst.attributes["friendly_name"]).lower())
    for ent in trackers:
        st = hass.states.get(ent)
        if st is None:
            continue
        if str(st.state).lower() in names or str(st.attributes.get("zone", "")).lower() in names:
            return True
    return False


def site_occupied(hass: HomeAssistant, site: dict) -> bool:
    persons = _zone_persons(hass, site["zone"])
    if persons is None:
        return True
    return bool(persons) or device_presence(hass, site) or sensor_presence(hass, site)


async def async_route(hass: HomeAssistant, store: dict, opts: dict, call: dict) -> list[str]:
    """Deliver a notification. Returns a log of decisions."""
    opts = {**DEFAULTS, **opts}
    prio = call.get("priority", "normal")
    qb = call.get("quiet_behavior") or DEFAULT_QB.get(prio, "silent")
    ch = call.get("channel", "push")
    gid = (call.get("target") or "").removeprefix("notify_")
    sites = resolve_sites(store, call.get("site") or [])
    fallback = call.get("if_nobody_there", "drop")
    dry = opts[CONF_DRY_RUN]
    log: list[str] = []

    if ch in ("push", "both"):
        members = {k: p for k, p in store["phones"].items() if gid in p.get("groups", [])}
        near = {k: person_near(hass, p.get("person"), sites) for k, p in members.items()}
        if sites and members and not any(near.values()) and fallback == "everyone":
            near = {k: True for k in members}
            log.append("nobody at site: sending to whole group")
        for key, ph in members.items():
            if not near[key]:
                log.append(f"{key}: away")
                continue
            now = local_now(ph.get("tz")).time()
            quiet = opts[CONF_QUIET_ENABLED] and in_window(now, _t(ph["start"]), _t(ph["end"]))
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
        speak_to: list[str] = []
        for ent, sp in store["speakers"].items():
            if gid not in sp.get("groups", []):
                continue
            site = store.get("sites", {}).get(sp.get("site") or "")
            if sites:
                if not site or sp["site"] not in {s["id"] for s in sites}:
                    log.append(f"{ent}: other site")
                    continue
            if site and prio != "critical" and voice_suspended(site):
                log.append(f"{ent}: voice suspended")
                continue
            # Voice never crosses locations: a speaker only speaks when
            # someone is at its own site (unless the alert asks for
            # if_nobody_there=everyone).
            if site and not site_occupied(hass, site) and fallback != "everyone":
                log.append(f"{ent}: nobody at site")
                continue
            now = local_now(site["tz"] if site else None).time()
            quiet = opts[CONF_QUIET_ENABLED] and in_window(
                now, _t(opts[CONF_VOICE_START]), _t(opts[CONF_VOICE_END]))
            if quiet and qb != "deliver":
                log.append(f"{ent}: dropped (quiet)")
                continue
            log.append(f"{ent}: deliver")
            speak_to.append(ent)
        if speak_to and not dry:
            await hass.services.async_call(
                "notify", "send_message", {"message": call["message"]},
                target={"entity_id": speak_to}, blocking=False)
    if not log:
        log.append(f"no recipients in group '{gid}'")
    _LOGGER.info("notify_router %s: %s", gid, "; ".join(log))
    return log


ACTIVITY_LIMIT = 100


def record_activity(data: dict, call: dict, decisions: list[str], dry_run: bool, now_iso: str) -> None:
    """Append one entry to the rolling activity log (newest last, capped)."""
    log = data.setdefault("activity", [])
    log.append({
        "ts": now_iso,
        "title": call.get("title") or "",
        "message": (call.get("message") or "")[:200],
        "target": call.get("target") or "",
        "priority": call.get("priority", "normal"),
        "channel": call.get("channel", "push"),
        "site": list(call.get("site") or []),
        "decisions": list(decisions),
        "dry_run": bool(dry_run),
    })
    del log[:-ACTIVITY_LIMIT]
