"""Routing logic."""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, time
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (ANDROID_CRITICAL_CHANNEL, ANDROID_QUIET_CHANNEL, CONF_ACTIVITY_CHARS,
                    CONF_ACTIVITY_LIMIT, CONF_DRY_RUN, CONF_IF_NOBODY, CONF_NIGHT_END,
                    CONF_NIGHT_START, CONF_PRESENCE_MINUTES, CONF_QB_NORMAL, CONF_QUIET_ENABLED, CONF_VOICE_END,
                    CONF_VOICE_START, CONF_TZ_LOOKUP, DEFAULT_PLATFORM, DEFAULTS, MAX_ATTRIBUTE_BYTES, QB_OPTION,
                    TIME_ZONE_ATTRIBUTES, TZ_LOOKUP_DECIMALS)
from .tz_lookup import async_fetch_tz

_LOGGER = logging.getLogger(__name__)

# Kept for backwards compatibility; the effective values come from the options.
DEFAULT_QB = {p: DEFAULTS[o] for p, o in QB_OPTION.items()}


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


def within_radius(hass: HomeAssistant, entity: str, site: dict) -> bool:
    """True if the person or device tracker is within the site's notify radius of its zone center."""
    radius = site.get("notify_radius_m")
    if not radius:
        return False
    pst, zst = hass.states.get(entity), hass.states.get(site["zone"])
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
    return any(within_radius(hass, person, s) for s in sites)


def phone_trackers(phone: dict) -> list[str]:
    """The device's own trackers (up to v0.10 a device had a single one)."""
    return list(phone.get("trackers") or ([phone["tracker"]] if phone.get("tracker") else []))


def located_at(st) -> float:
    """When the tracker located the device, as a timestamp.

    iCloud3 rewrites its state on every poll, so its own last_timestamp says
    when the location itself is from. Other trackers use the state's age.
    """
    try:
        if ts := float(st.attributes.get("last_timestamp") or 0):
            return ts
    except (TypeError, ValueError):
        pass
    updated = getattr(st, "last_updated", None)
    return updated.timestamp() if updated else 0


def usable_tracker(hass: HomeAssistant, phone: dict) -> str | None:
    """The device's own tracker with the most recent location, if any reports one."""
    known = []
    for ent in phone_trackers(phone):
        st = hass.states.get(ent)
        if st is not None and st.state not in ("unavailable", "unknown"):
            known.append((located_at(st), ent))
    return max(known, key=lambda k: k[0])[1] if known else None


def device_near(hass: HomeAssistant, phone: dict, sites: list[dict]) -> bool:
    """True if no filter applies, or the device is at a site or within its notify radius.

    Uses the device's own tracker, so a tablet left elsewhere does not follow its
    owner. Without a usable tracker it follows the assigned person.
    """
    tracker = usable_tracker(hass, phone)
    if not sites or not tracker:
        return person_near(hass, phone.get("person"), sites)
    known = [s for s in sites if hass.states.get(s["zone"]) is not None]
    if not known:
        return True
    return any(tracker_in_zone(hass, tracker, s["zone"]) or within_radius(hass, tracker, s) for s in known)


def valid_tz(name) -> str | None:
    """The name if it is a time zone this system knows."""
    try:
        return name if name and ZoneInfo(str(name)) else None
    except Exception:  # noqa: BLE001
        return None


def reported_tz(hass: HomeAssistant, tracker: str) -> str | None:
    """The time zone reported by the companion app on the tracker's device.

    iOS: the Geocoded Location sensor. Android: the Current Time Zone sensor.
    """
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    entry = reg.async_get(tracker)
    if entry is None or not entry.device_id:
        return None
    for ent in er.async_entries_for_device(reg, entry.device_id):
        st = hass.states.get(ent.entity_id) if ent.domain == "sensor" else None
        if st is None or st.state in ("unavailable", "unknown"):
            continue
        for attr in TIME_ZONE_ATTRIBUTES:
            if tz := valid_tz(st.attributes.get(attr)):
                return tz
    return None


# Rounded (latitude, longitude) to time zone, for spots already looked up.
_TZ_CACHE: dict[tuple[float, float], str] = {}


async def async_public_tz(hass: HomeAssistant, phone: dict) -> str | None:
    """The time zone at the device's approximate location, from a public service."""
    tracker = usable_tracker(hass, phone)
    st = hass.states.get(tracker) if tracker else None
    try:
        spot = (round(float(st.attributes["latitude"]), TZ_LOOKUP_DECIMALS),
                round(float(st.attributes["longitude"]), TZ_LOOKUP_DECIMALS))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if spot not in _TZ_CACHE:
        tz = valid_tz(await async_fetch_tz(hass, *spot))
        if not tz:
            return None
        _TZ_CACHE[spot] = tz
    return _TZ_CACHE[spot]


def location_tz(hass: HomeAssistant, store: dict, phone: dict) -> tuple[str | None, str | None]:
    """The time zone where the device is and how it is known, or (None, None).

    The site the device is at wins, then what the device itself reports.
    """
    tracker = usable_tracker(hass, phone)
    if not tracker:
        return None, None
    for site in store.get("sites", {}).values():
        if valid_tz(site.get("tz")) and (tracker_in_zone(hass, tracker, site["zone"])
                                         or within_radius(hass, tracker, site)):
            return site["tz"], "site"
    # Any of the trackers may belong to the companion app, which reports the zone.
    for ent in phone_trackers(phone):
        try:
            if tz := reported_tz(hass, ent):
                return tz, "app"
        except Exception:  # noqa: BLE001 - a time zone lookup must never block an alert
            _LOGGER.exception("Could not read the time zone of %s", ent)
    return None, None


async def async_time_zones(hass: HomeAssistant, store: dict, opts: dict) -> dict[str, dict]:
    """Per mobile device, for the settings page: the detected time zone and the default.

    source is site, app or lookup. detected is None while the location gives no
    time zone; the default is then in use.
    """
    out = {}
    for key, ph in store["phones"].items():
        tz, source = location_tz(hass, store, ph)
        if not tz and {**DEFAULTS, **opts}[CONF_TZ_LOOKUP]:
            tz = await async_public_tz(hass, ph)
            source = "lookup" if tz else None
        out[key] = {"detected": tz, "source": source,
                    "default": valid_tz(ph.get("tz")) or str(dt_util.DEFAULT_TIME_ZONE)}
    return out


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


DEFAULT_PRESENCE_MINUTES = DEFAULTS[CONF_PRESENCE_MINUTES]


def sensor_presence(hass: HomeAssistant, site: dict, now: datetime | None = None,
                    default_minutes: int = DEFAULT_PRESENCE_MINUTES) -> bool:
    """True if any presence sensor of the site is on, or changed recently."""
    minutes = site.get("presence_minutes") or default_minutes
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


def tracker_in_zone(hass: HomeAssistant, tracker: str, zone: str) -> bool:
    """True if a device tracker (mobile app, iCloud3, ...) is in the zone."""
    st = hass.states.get(tracker)
    if st is None:
        return False
    if zone in (st.attributes.get("in_zones") or []):
        return True
    names = {zone.split(".", 1)[-1].lower()}
    zst = hass.states.get(zone)
    if zst is not None and zst.attributes.get("friendly_name"):
        names.add(str(zst.attributes["friendly_name"]).lower())
    return str(st.state).lower() in names or str(st.attributes.get("zone", "")).lower() in names


def device_presence(hass: HomeAssistant, site: dict) -> bool:
    """True if any of the site's presence devices is in its zone."""
    return any(tracker_in_zone(hass, t, site["zone"]) for t in site.get("presence_devices") or [])


def site_occupied(hass: HomeAssistant, site: dict,
                  default_minutes: int = DEFAULT_PRESENCE_MINUTES) -> bool:
    persons = _zone_persons(hass, site["zone"])
    if persons is None:
        return True
    return (bool(persons) or device_presence(hass, site)
            or sensor_presence(hass, site, default_minutes=default_minutes))


def nearest_member(hass: HomeAssistant, members: dict, sites: list[dict]) -> tuple[str, float] | None:
    """The (key, meters) of the member whose device (or person) is closest to any of the sites' zones."""
    best: tuple[str, float] | None = None
    for key, ph in members.items():
        ent = usable_tracker(hass, ph) or ph.get("person")
        pst = hass.states.get(ent) if ent else None
        if pst is None:
            continue
        for site in sites:
            zst = hass.states.get(site["zone"])
            if zst is None:
                continue
            try:
                d = distance_m(float(pst.attributes["latitude"]), float(pst.attributes["longitude"]),
                               float(zst.attributes["latitude"]), float(zst.attributes["longitude"]))
            except (KeyError, TypeError, ValueError):
                continue
            if best is None or d < best[1]:
                best = (key, d)
    return best


def push_data(platform: str | None, mode: str, prio: str) -> dict:
    """Platform specific mobile_app payload for one delivery.

    mode is deliver or silent (drop never reaches here). iOS uses
    interruption levels; Android uses priority, ttl and notification channels;
    "other" adds nothing so any notify platform accepts it.
    """
    platform = platform or DEFAULT_PLATFORM
    if platform == "ios":
        push: dict = {}
        if mode == "silent":
            push["interruption-level"] = "passive"
        elif prio == "time_sensitive":
            push["interruption-level"] = "time-sensitive"
        elif prio == "critical":
            push["interruption-level"] = "critical"
            push["sound"] = {"name": "default", "critical": 1, "volume": 1.0}
        return {"push": push}
    if platform == "android":
        if mode == "silent":
            return {"channel": ANDROID_QUIET_CHANNEL, "importance": "low"}
        if prio == "critical":
            return {"channel": ANDROID_CRITICAL_CHANNEL, "importance": "high", "priority": "high", "ttl": 0}
        if prio == "time_sensitive":
            return {"priority": "high", "ttl": 0}
    return {}


def fit_activity(entries: list[dict], shown: int, max_bytes: int = MAX_ATTRIBUTE_BYTES) -> list[dict]:
    """Newest-first slice of the log that fits both a count and a serialized size."""
    out = list(reversed(entries))[:max(shown, 0)]
    while out and len(json.dumps(out, separators=(",", ":"))) > max_bytes:
        out.pop()
    return out


def night_active(opts: dict, tz_name: str | None) -> bool:
    """True when the site-local time is inside the configured night window."""
    return in_window(local_now(tz_name).time(), _t(opts[CONF_NIGHT_START]), _t(opts[CONF_NIGHT_END]))


def voice_window(site: dict | None, opts: dict) -> tuple[time, time]:
    """A site's own voice quiet hours, else the global ones. Equal start and end = no quiet hours."""
    if site and site.get("voice_quiet_start") and site.get("voice_quiet_end"):
        return _t(site["voice_quiet_start"]), _t(site["voice_quiet_end"])
    return _t(opts[CONF_VOICE_START]), _t(opts[CONF_VOICE_END])


async def async_route(hass: HomeAssistant, store: dict, opts: dict, call: dict) -> list[str]:
    """Deliver a notification. Returns a log of decisions."""
    opts = {**DEFAULTS, **opts}
    prio = call.get("priority", "normal")
    ch = call.get("channel", "push")
    gid = (call.get("target") or "").removeprefix("notify_")
    sites = resolve_sites(store, call.get("site") or [])
    fallback = call.get("if_nobody_there") or opts[CONF_IF_NOBODY]
    dry = opts[CONF_DRY_RUN]
    log: list[str] = []

    if call.get("escalate_at_night") and prio != "critical":
        tz = next((s.get("tz") for s in sites if s.get("tz")), None)
        if night_active(opts, tz):
            log.append(f"night: {prio} raised to critical")
            prio = "critical"
    qb = call.get("quiet_behavior") or opts[QB_OPTION.get(prio, CONF_QB_NORMAL)]

    if ch in ("push", "both"):
        members = {k: p for k, p in store["phones"].items() if gid in p.get("groups", [])}
        near = {k: device_near(hass, p, sites) for k, p in members.items()}
        if sites and members and not any(near.values()) and fallback in ("everyone", "nearest"):
            pick = nearest_member(hass, members, sites) if fallback == "nearest" else None
            if pick:
                near = {k: k == pick[0] for k in members}
                log.append(f"nobody at site: sending to nearest ({pick[0]}, {pick[1] / 1609.344:.1f} mi)")
            else:
                near = {k: True for k in members}
                log.append("nobody at site: sending to whole group")
        for key, ph in members.items():
            if not near[key]:
                log.append(f"{key}: away")
                continue
            # Quiet hours follow the device; its configured zone is the fallback.
            device_tz, _ = location_tz(hass, store, ph)
            # Only when the time matters: an alert that quiet hours cannot change never waits.
            if not device_tz and opts[CONF_TZ_LOOKUP] and opts[CONF_QUIET_ENABLED] and qb != "deliver":
                device_tz = await async_public_tz(hass, ph)
            now = local_now(device_tz or ph.get("tz")).time()
            where = f" ({device_tz})" if device_tz else ""
            quiet = opts[CONF_QUIET_ENABLED] and in_window(now, _t(ph["start"]), _t(ph["end"]))
            mode = qb if quiet else "deliver"
            if mode == "drop":
                log.append(f"{key}: dropped (quiet){where}")
                continue
            data = {**push_data(ph.get("platform"), mode, prio), **(call.get("data") or {})}
            if call.get("tag"):
                data["tag"] = call["tag"]
            log.append(f"{key}: {mode}{where}")
            if not dry:
                payload = {"message": call["message"], "data": data}
                # Notify actions reject title: None, so only send a title that was given.
                if call.get("title"):
                    payload["title"] = call["title"]
                await hass.services.async_call(
                    "notify", ph["notify_service"], payload, blocking=False)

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
            if site and not site_occupied(hass, site, opts[CONF_PRESENCE_MINUTES]) and fallback != "everyone":
                log.append(f"{ent}: nobody at site")
                continue
            now = local_now(site["tz"] if site else None).time()
            start, end = voice_window(site, opts)
            quiet = opts[CONF_QUIET_ENABLED] and in_window(now, start, end)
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


ACTIVITY_LIMIT = DEFAULTS[CONF_ACTIVITY_LIMIT]


def record_activity(data: dict, call: dict, decisions: list[str], dry_run: bool, now_iso: str,
                    limit: int = ACTIVITY_LIMIT, max_chars: int = DEFAULTS[CONF_ACTIVITY_CHARS]) -> None:
    """Append one entry to the rolling activity log (newest last, capped)."""
    log = data.setdefault("activity", [])
    log.append({
        "ts": now_iso,
        "title": call.get("title") or "",
        "message": (call.get("message") or "")[:max_chars],
        "target": call.get("target") or "",
        "priority": call.get("priority", "normal"),
        "channel": call.get("channel", "push"),
        "site": list(call.get("site") or []),
        "decisions": list(decisions),
        "dry_run": bool(dry_run),
    })
    del log[:-max(limit, 1)]
