"""Unit tests for the pure routing logic (no Home Assistant install needed)."""
import asyncio
import importlib.util
import sys
import types
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

# Stub the few Home Assistant modules router.py imports.
ha = types.ModuleType("homeassistant"); core = types.ModuleType("homeassistant.core")
util = types.ModuleType("homeassistant.util"); dt = types.ModuleType("homeassistant.util.dt")
core.HomeAssistant = object
dt.DEFAULT_TIME_ZONE = ZoneInfo("UTC")
from datetime import datetime, timezone
dt.utcnow = lambda: datetime(2026, 12, 13, 13, 0, tzinfo=timezone.utc)  # 07:00 Chicago, 08:00 New York
util.dt = dt
for n, m in {"homeassistant": ha, "homeassistant.core": core, "homeassistant.util": util,
             "homeassistant.util.dt": dt}.items():
    sys.modules[n] = m

root = Path(__file__).parent.parent / "custom_components" / "notify_router"
pkg = types.ModuleType("nr"); pkg.__path__ = [str(root)]; sys.modules["nr"] = pkg
for name in ("const", "router"):
    spec = importlib.util.spec_from_file_location(f"nr.{name}", root / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[f"nr.{name}"] = mod
    spec.loader.exec_module(mod)
router = sys.modules["nr.router"]


class State:
    def __init__(self, persons, state="", last_changed=None):
        self.attributes = {"persons": persons}; self.state = state; self.last_changed = last_changed


class Services:
    def __init__(self): self.calls = []
    async def async_call(self, *a, **k): self.calls.append((a, k))


class Hass:
    def __init__(self, zones): self._z = zones; self.services = Services()
    class _S:  # noqa
        pass
    @property
    def states(self):
        z = self._z
        return types.SimpleNamespace(get=lambda e: State(z[e]) if e in z else None)


STORE = {
    "groups": {},
    "sites": {"a": {"zone": "zone.a", "tz": "America/New_York"},
              "b": {"zone": "zone.b", "tz": "America/Chicago"}},
    "phones": {"p1": {"notify_service": "p1", "groups": ["g"], "start": "22:00:00", "end": "08:00:00",
                      "tz": "America/Chicago", "person": "person.x"}},
    "speakers": {"notify.sa": {"groups": ["g"], "site": "a"}, "notify.sb": {"groups": ["g"], "site": "b"}},
}


def run(hass, **call):
    call.setdefault("message", "m"); call.setdefault("target", "g")
    return asyncio.run(router.async_route(hass, STORE, {"dry_run": True}, call))


def test_in_window_wraps_midnight():
    assert router.in_window(time(23), time(22), time(8))
    assert router.in_window(time(7), time(22), time(8))
    assert not router.in_window(time(12), time(22), time(8))
    assert not router.in_window(time(12), time(0), time(0))


def test_quiet_phone_is_silent_in_its_own_zone():
    out = run(Hass({"zone.a": [], "zone.b": ["person.x"]}), channel="push")
    assert out == ["p1: silent"]  # 07:00 Chicago is inside 22-08


def test_critical_not_silenced():
    out = run(Hass({}), channel="push", priority="critical")
    assert out == ["p1: deliver"]


def test_site_filters_phone_and_speakers_and_uses_site_tz():
    h = Hass({"zone.a": [], "zone.b": ["person.x"]})
    out = run(h, channel="both", site=["b"])
    assert "p1: silent" in out and "notify.sa: other site" in out
    assert "notify.sb: dropped (quiet)" in out  # 07:00 Chicago is quiet


def test_empty_site_drops_unless_everyone():
    h = Hass({"zone.a": [], "zone.b": ["person.x"]})
    out = run(h, channel="both", site=["a"])
    assert "p1: away" in out and "notify.sa: nobody at site" in out
    out = run(h, channel="both", site=["a"], if_nobody_there="everyone")
    assert "notify.sa: deliver" in out  # New York is 08:00, past quiet end


def test_unknown_group_logs():
    assert run(Hass({}), target="nope") == ["no recipients in group 'nope'"]


def test_activity_log_is_capped_and_ordered():
    data = {}
    for i in range(router.ACTIVITY_LIMIT + 5):
        router.record_activity(data, {"message": f"m{i}", "target": "g", "site": ["a"]}, ["p1: silent"], False, f"t{i}")
    log = data["activity"]
    assert len(log) == router.ACTIVITY_LIMIT
    assert log[-1]["message"] == f"m{router.ACTIVITY_LIMIT + 4}" and log[0]["message"] == "m5"
    assert log[-1]["site"] == ["a"] and log[-1]["decisions"] == ["p1: silent"]


def test_voice_never_crosses_locations():
    h = Hass({"zone.a": ["person.x"], "zone.b": []})
    out = run(h, channel="voice", priority="critical")  # no site
    assert "notify.sa: deliver" in out and "notify.sb: nobody at site" in out
    out = run(h, channel="voice", priority="critical", site=["b"])
    assert "notify.sa: other site" in out and "notify.sb: nobody at site" in out


def test_voice_suspension():
    from datetime import datetime, timedelta, timezone
    now = router.dt_util.utcnow()
    assert not router.voice_suspended({})
    assert router.voice_suspended({"voice_suspended_until": "indefinite"})
    assert router.voice_suspended({"voice_suspended_until": (now + timedelta(hours=1)).isoformat()})
    assert not router.voice_suspended({"voice_suspended_until": (now - timedelta(hours=1)).isoformat()})
    h = Hass({"zone.a": ["person.x"], "zone.b": ["person.x"]})
    store = {**STORE, "sites": {**STORE["sites"], "a": {**STORE["sites"]["a"], "voice_suspended_until": "indefinite"}}}
    def go(**c):
        c.setdefault("message", "m"); c.setdefault("target", "g")
        return asyncio.run(router.async_route(h, store, {"dry_run": True}, c))
    assert "notify.sa: voice suspended" in go(channel="voice")
    assert "notify.sa: deliver" in go(channel="voice", priority="critical")


def test_presence_sensors_count_as_occupied():
    from datetime import timedelta
    now = router.dt_util.utcnow()
    site = {"zone": "zone.a", "presence_entities": ["binary_sensor.m"], "presence_minutes": 30}
    def hass(state, age_min=0):
        h = Hass({"zone.a": []})
        base = h.states
        h2 = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: (
            State([], state, now - timedelta(minutes=age_min)) if e == "binary_sensor.m" else base.get(e))))
        return h2
    assert router.site_occupied(hass("on", 600), site)
    assert router.site_occupied(hass("off", 10), site)       # went idle recently
    assert not router.site_occupied(hass("off", 90), site)   # idle too long
    assert not router.site_occupied(hass("unavailable", 1), site)
    assert not router.site_occupied(hass("on"), {"zone": "zone.a"})  # no sensors configured


def test_device_trackers_count_as_presence():
    class St:
        def __init__(self, state, attrs=None): self.state = state; self.attributes = attrs or {}
    states = {"zone.cabin": St("0", {"friendly_name": "Cabin Place"}),
              "device_tracker.ic_in": St("Cabin Place"), "device_tracker.ic_attr": St("not_home", {"zone": "cabin"}),
              "device_tracker.away": St("not_home"), "zone.home": St("0", {"friendly_name": "Home"}),
              "device_tracker.h": St("home")}
    h = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: states.get(e)))
    site = lambda z, *t: {"zone": z, "presence_devices": list(t)}
    assert router.device_presence(h, site("zone.cabin", "device_tracker.ic_in"))
    assert router.device_presence(h, site("zone.cabin", "device_tracker.ic_attr"))
    assert not router.device_presence(h, site("zone.cabin", "device_tracker.away"))
    assert router.device_presence(h, site("zone.home", "device_tracker.h"))
    assert not router.device_presence(h, site("zone.cabin"))
    assert not router.device_presence(h, site("zone.cabin", "device_tracker.missing"))


def test_notify_radius_extends_person_near():
    class St:
        def __init__(self, attrs, state=""): self.attributes = attrs; self.state = state
    # zone center at 0,0; ~0.5 mi north ≈ 0.0072 deg; ~3 mi north ≈ 0.0435 deg
    near, far = {"latitude": 0.0072, "longitude": 0}, {"latitude": 0.0435, "longitude": 0}
    states = {"zone.a": St({"persons": [], "latitude": 0, "longitude": 0}),
              "person.near": St(near), "person.far": St(far), "person.nogps": St({})}
    h = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: states.get(e)))
    site = {"id": "a", "zone": "zone.a"}
    assert not router.person_near(h, "person.near", [site])                       # no radius: zone only
    site1 = {**site, "notify_radius_m": 1609}
    assert router.person_near(h, "person.near", [site1])
    assert not router.person_near(h, "person.far", [site1])
    assert not router.person_near(h, "person.nogps", [site1])
    assert router.distance_m(0, 0, 0.0145, 0) > 1500 and router.distance_m(0, 0, 0.0145, 0) < 1700
