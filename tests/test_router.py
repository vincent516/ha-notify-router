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
for name in ("const", "tz_lookup", "router"):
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


# ---- v0.8: configurable behavior -------------------------------------------------

def go(hass, store=None, opts=None, **call):
    call.setdefault("message", "m"); call.setdefault("target", "g")
    return asyncio.run(router.async_route(hass, store or STORE, {"dry_run": True, **(opts or {})}, call))


def test_quiet_behavior_is_configurable_per_priority():
    h = Hass({})
    assert go(h, channel="push") == ["p1: silent"]                                      # default normal = silent
    assert go(h, opts={"quiet_normal": "drop"}, channel="push") == ["p1: dropped (quiet)"]
    assert go(h, opts={"quiet_time_sensitive": "silent"}, channel="push", priority="time_sensitive") == ["p1: silent"]
    assert go(h, opts={"quiet_critical": "silent"}, channel="push", priority="critical") == ["p1: silent"]
    # a per-call override still wins
    assert go(h, opts={"quiet_normal": "drop"}, channel="push", quiet_behavior="deliver") == ["p1: deliver"]


def test_voice_quiet_follows_priority_option():
    h = Hass({"zone.b": ["person.x"], "zone.a": []})
    assert "notify.sb: dropped (quiet)" in go(h, channel="voice", site=["b"])
    assert "notify.sb: deliver" in go(h, opts={"quiet_normal": "deliver"}, channel="voice", site=["b"])


def test_site_voice_hours_override_global():
    h = Hass({"zone.a": ["person.x"], "zone.b": ["person.x"]})
    sites = {**STORE["sites"]}
    # Chicago is 07:00: global 22-08 is quiet, own 22-06 is not
    sites["b"] = {**sites["b"], "voice_quiet_start": "22:00:00", "voice_quiet_end": "06:00:00"}
    assert "notify.sb: deliver" in go(h, {**STORE, "sites": sites}, channel="voice")
    # equal start and end = never quiet
    sites["b"] = {**sites["b"], "voice_quiet_start": "00:00:00", "voice_quiet_end": "00:00:00"}
    assert "notify.sb: deliver" in go(h, {**STORE, "sites": sites}, channel="voice")
    # site a (08:00 New York) has no override: global window, not quiet at 08:00
    assert "notify.sa: deliver" in go(h, channel="voice")
    # a site with only one time set falls back to global
    sites["b"] = {**sites["b"], "voice_quiet_start": "22:00:00", "voice_quiet_end": ""}
    assert "notify.sb: dropped (quiet)" in go(h, {**STORE, "sites": sites}, channel="voice")


def test_push_payload_per_platform():
    assert router.push_data("ios", "deliver", "normal") == {"push": {}}
    assert router.push_data(None, "deliver", "time_sensitive") == {"push": {"interruption-level": "time-sensitive"}}
    assert router.push_data("ios", "silent", "normal") == {"push": {"interruption-level": "passive"}}
    crit = router.push_data("ios", "deliver", "critical")["push"]
    assert crit["interruption-level"] == "critical" and crit["sound"]["critical"] == 1
    assert router.push_data("android", "deliver", "normal") == {}
    assert router.push_data("android", "deliver", "time_sensitive") == {"priority": "high", "ttl": 0}
    a = router.push_data("android", "deliver", "critical")
    assert a["channel"] == "alarm_stream" and a["priority"] == "high" and a["ttl"] == 0 and "push" not in a
    q = router.push_data("android", "silent", "normal")
    assert q["channel"] == router.ANDROID_QUIET_CHANNEL and q["importance"] == "low"
    assert router.push_data("other", "deliver", "critical") == {}
    assert router.push_data("other", "silent", "normal") == {}


def test_phone_platform_reaches_service_call():
    store = {**STORE, "phones": {
        "ios1": {**STORE["phones"]["p1"], "notify_service": "ios1", "platform": "ios"},
        "and1": {**STORE["phones"]["p1"], "notify_service": "and1", "platform": "android"}}}
    h = Hass({})
    asyncio.run(router.async_route(h, store, {}, {"message": "m", "target": "g", "priority": "critical", "data": {"url": "/x"}}))
    sent = {a[1]: a[2]["data"] for a, _ in h.services.calls}
    assert sent["ios1"]["push"]["interruption-level"] == "critical" and sent["ios1"]["url"] == "/x"
    assert sent["and1"]["channel"] == "alarm_stream" and "push" not in sent["and1"] and sent["and1"]["url"] == "/x"


def test_escalate_at_night():
    h = Hass({})
    # 07:00 Chicago is outside 23-06 but inside a 06-08 window
    out = go(h, opts={"night_start": "06:00:00", "night_end": "08:00:00"}, channel="push", site=["b"],
             if_nobody_there="everyone", escalate_at_night=True)
    assert out[0] == "night: normal raised to critical" and "p1: deliver" in out   # critical is not silenced
    out = go(h, channel="push", escalate_at_night=True)                             # default window 23-06: 07:00 is outside
    assert out == ["p1: silent"]
    out = go(h, opts={"night_start": "06:00:00", "night_end": "08:00:00"}, channel="push")
    assert out == ["p1: silent"]                                                    # flag not set
    # the site's time zone decides: New York is 08:00 (outside 06-08), Chicago 07:00 (inside)
    opts = {"night_start": "06:00:00", "night_end": "08:00:00"}
    assert go(h, opts=opts, channel="push", site=["a"], escalate_at_night=True) == ["p1: silent"]
    assert go(h, opts=opts, channel="push", site=["b"], escalate_at_night=True)[0] == "night: normal raised to critical"
    # already critical: nothing to log
    assert go(h, opts=opts, channel="push", priority="critical", escalate_at_night=True) == ["p1: deliver"]


def test_default_if_nobody_there_is_an_option():
    h = Hass({"zone.a": [], "zone.b": ["person.x"]})
    assert "p1: away" in go(h, channel="push", site=["a"])
    out = go(h, opts={"if_nobody_there": "everyone"}, channel="push", site=["a"])
    assert "nobody at site: sending to whole group" in out
    # an explicit call value beats the option
    assert "p1: away" in go(h, opts={"if_nobody_there": "everyone"}, channel="push", site=["a"], if_nobody_there="drop")


def test_nearest_fallback_picks_closest_person():
    class St:
        def __init__(self, attrs, state=""): self.attributes = attrs; self.state = state
    states = {"zone.a": St({"persons": [], "latitude": 0, "longitude": 0}),
              "person.near": St({"latitude": 0.01, "longitude": 0}), "person.far": St({"latitude": 0.5, "longitude": 0}),
              "person.nogps": St({})}
    h = types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: states.get(e)),
                              services=Services())
    store = {"groups": {}, "sites": {"a": {"zone": "zone.a", "tz": None}}, "speakers": {},
             "phones": {k: {"notify_service": k, "groups": ["g"], "start": "00:00:00", "end": "00:00:00", "tz": None,
                            "person": f"person.{k}"} for k in ("near", "far", "nogps")}}
    out = asyncio.run(router.async_route(h, store, {"dry_run": True},
                                         {"message": "m", "target": "g", "site": ["a"], "if_nobody_there": "nearest"}))
    assert out[0].startswith("nobody at site: sending to nearest (near,")
    assert "near: deliver" in out and "far: away" in out and "nogps: away" in out
    # nobody has GPS: falls back to the whole group
    states["person.near"] = St({}); states["person.far"] = St({})
    out = asyncio.run(router.async_route(h, store, {"dry_run": True},
                                         {"message": "m", "target": "g", "site": ["a"], "if_nobody_there": "nearest"}))
    assert out[0] == "nobody at site: sending to whole group"
    # voice: nearest is not everyone, so speakers at an empty site stay quiet
    store["speakers"] = {"notify.sa": {"groups": ["g"], "site": "a"}}
    out = asyncio.run(router.async_route(h, store, {"dry_run": True},
                                         {"message": "m", "target": "g", "site": ["a"], "channel": "voice",
                                          "if_nobody_there": "nearest"}))
    assert out == ["notify.sa: nobody at site"]


def test_presence_minutes_default_is_an_option():
    from datetime import timedelta
    now = router.dt_util.utcnow()
    site = {"zone": "zone.a", "presence_entities": ["binary_sensor.m"]}
    def hass(age):
        base = Hass({"zone.a": []}).states
        return types.SimpleNamespace(states=types.SimpleNamespace(get=lambda e: (
            State([], "off", now - timedelta(minutes=age)) if e == "binary_sensor.m" else base.get(e))))
    assert router.site_occupied(hass(20), site)                       # default 30
    assert not router.site_occupied(hass(20), site, default_minutes=5)
    assert router.site_occupied(hass(20), {**site, "presence_minutes": 60}, default_minutes=5)  # site wins


def test_activity_limits_are_parameters():
    data = {}
    for i in range(10):
        router.record_activity(data, {"message": "x" * 50, "target": "g"}, ["d"], False, f"t{i}", limit=3, max_chars=10)
    assert len(data["activity"]) == 3 and data["activity"][-1]["ts"] == "t9"
    assert data["activity"][0]["message"] == "x" * 10


def test_fit_activity_respects_count_and_size():
    entries = [{"ts": str(i), "message": "m" * 100, "decisions": ["d"] * 5} for i in range(40)]
    assert [e["ts"] for e in router.fit_activity(entries, 3)] == ["39", "38", "37"]
    small = router.fit_activity(entries, 40, max_bytes=2000)
    assert 0 < len(small) < 40 and small[0]["ts"] == "39"
    assert len(router.json.dumps(small, separators=(",", ":"))) <= 2000
    assert router.fit_activity(entries, 0) == [] and router.fit_activity([], 5) == []


def test_defaults_have_one_source():
    c = sys.modules["nr.const"]
    assert c.DEFAULTS["phone_quiet_start"] == "22:00:00" and c.DEFAULTS["presence_minutes"] == 30
    assert router.DEFAULT_QB == {"critical": "deliver", "time_sensitive": "deliver", "normal": "silent"}
    assert set(c.QB_OPTION) == set(c.PRIORITIES) and c.SUSPEND_MINUTES[-1] == 0


def test_title_is_only_sent_when_given():
    def sent(**call):
        h = Hass({"zone.a": ["person.x"]})
        asyncio.run(router.async_route(h, STORE, {}, {"message": "m", "target": "g", "channel": "push", **call}))
        return h.services.calls[0][0][2]
    assert "title" not in sent()
    assert "title" not in sent(title=None)
    assert sent(title="T")["title"] == "T"


def _device_hass(ipad, person_zone="zone.a"):
    class St:
        def __init__(self, state="", **attrs):
            self.state, self.attributes = state, attrs
    states = {"zone.a": St(persons=["person.x"] if person_zone == "zone.a" else [], friendly_name="Home",
                           latitude=0, longitude=0),
              "zone.b": St(persons=["person.x"] if person_zone == "zone.b" else [], friendly_name="Cabin Place",
                           latitude=10, longitude=0),
              "person.x": St("home", latitude=0, longitude=0)}
    if ipad:
        states["device_tracker.ipad"] = St(*ipad[:1], **ipad[1])
    h = types.SimpleNamespace(states=types.SimpleNamespace(get=states.get), services=Services())
    return h


def _device_route(h, site, sites=None, **call):
    phone = {"notify_service": "x", "groups": ["g"], "start": "00:00:00", "end": "00:00:00", "tz": None, "person": "person.x"}
    store = {"groups": {}, "speakers": {}, "sites": sites or STORE["sites"],
             "phones": {"phone": phone, "ipad": {**phone, "tracker": "device_tracker.ipad"}}}
    return asyncio.run(router.async_route(h, store, {"dry_run": True},
                                          {"message": "m", "target": "g", "site": [site], **call}))


def test_site_alerts_follow_the_device_not_its_person():
    for ipad in (("Cabin Place", {}), ("x", {"in_zones": ["zone.b"]}), ("not_home", {"zone": "b"})):
        h = _device_hass(ipad)
        assert _device_route(h, "a") == ["phone: deliver", "ipad: away"]
        assert _device_route(h, "b") == ["phone: away", "ipad: deliver (America/Chicago)"]


def test_device_without_location_follows_its_person():
    for ipad in (None, ("unavailable", {}), ("unknown", {})):
        assert _device_route(_device_hass(ipad), "a") == ["phone: deliver", "ipad: deliver"]
        assert _device_route(_device_hass(ipad), "b") == ["phone: away", "ipad: away"]


def test_radius_and_nearest_use_the_device_location():
    h = _device_hass(("not_home", {"latitude": 10.005, "longitude": 0}))  # ~560 m from zone.b
    assert _device_route(h, "b") == ["phone: away", "ipad: away"]
    sites = {"b": {"zone": "zone.b", "tz": None, "notify_radius_m": 1000}}
    assert _device_route(h, "b", sites) == ["phone: away", "ipad: deliver"]
    out = _device_route(h, "b", if_nobody_there="nearest")
    assert out[0].startswith("nobody at site: sending to nearest (ipad,") and "phone: away" in out


def _registry(monkeypatch, sensors):
    """Stub the entity registry: the tracker's device also owns these sensors."""
    er = types.ModuleType("homeassistant.helpers.entity_registry")
    ents = [types.SimpleNamespace(entity_id=e, domain="sensor", device_id="d") for e in sensors]
    trk = types.SimpleNamespace(entity_id="device_tracker.ipad", domain="device_tracker", device_id="d")
    er.async_get = lambda hass: types.SimpleNamespace(async_get=lambda e: trk if e == trk.entity_id else None)
    er.async_entries_for_device = lambda reg, d: [trk, *ents]
    helpers = types.ModuleType("homeassistant.helpers"); helpers.entity_registry = er
    monkeypatch.setitem(sys.modules, "homeassistant.helpers", helpers)
    monkeypatch.setitem(sys.modules, "homeassistant.helpers.entity_registry", er)


def _tz_route(h, tz="America/Chicago", tracker="device_tracker.ipad", sites=None):
    store = {"groups": {}, "speakers": {}, "sites": sites or STORE["sites"], "phones": {"ipad": {
        "notify_service": "x", "groups": ["g"], "start": "22:00:00", "end": "08:00:00", "tz": tz, "tracker": tracker}}}
    return asyncio.run(router.async_route(h, store, {"dry_run": True}, {"message": "m", "target": "g"}))


# The clock is stubbed at 07:00 Chicago (quiet) and 08:00 New York (not quiet).
def test_quiet_hours_use_the_time_zone_of_the_site_the_device_is_at():
    assert _tz_route(_device_hass(("Home", {}))) == ["ipad: deliver (America/New_York)"]
    assert _tz_route(_device_hass(("Cabin Place", {})), tz="America/New_York") == ["ipad: silent (America/Chicago)"]


def test_quiet_hours_use_the_time_zone_the_device_reports(monkeypatch):
    for attr in ("Time Zone", "time_zone_id"):
        h = _device_hass(("not_home", {"latitude": 50, "longitude": 50}))
        get = h.states.get
        sensor = types.SimpleNamespace(state="somewhere", attributes={attr: "America/New_York"})
        h.states.get = lambda e, get=get, s=sensor: s if e == "sensor.geo" else get(e)
        _registry(monkeypatch, ["sensor.disabled", "sensor.geo"])
        assert _tz_route(h) == ["ipad: deliver (America/New_York)"]
        sensor.attributes = {attr: "Not/AZone"}
        assert _tz_route(h) == ["ipad: silent"]
        sensor.attributes, sensor.state = {attr: "America/New_York"}, "unavailable"
        assert _tz_route(h) == ["ipad: silent"]


def test_configured_time_zone_is_the_fallback():
    away = _device_hass(("not_home", {}))
    # No registry here: the lookup fails, and the alert must still go out.
    assert _tz_route(away) == ["ipad: silent"]
    assert _tz_route(away, tz="America/New_York") == ["ipad: deliver"]
    assert _tz_route(_device_hass(("unavailable", {}))) == ["ipad: silent"]
    assert _tz_route(_device_hass(("Home", {})), tracker=None) == ["ipad: silent"]


def _two_trackers(app, icloud):
    h = _device_hass(None)
    get = h.states.get
    trk = {"device_tracker.app": app, "device_tracker.icloud": icloud}
    h.states.get = lambda e: trk.get(e) or get(e)
    return h


def _trk(state, updated, **attrs):
    return types.SimpleNamespace(state=state, attributes=attrs,
                                 last_updated=datetime.fromtimestamp(updated, timezone.utc))


def test_most_recent_of_several_trackers_is_used():
    phone = {"trackers": ["device_tracker.app", "device_tracker.icloud"]}
    use = lambda a, i: router.usable_tracker(_two_trackers(a, i), phone)
    assert use(_trk("x", 200), _trk("x", 100)) == "device_tracker.app"
    assert use(_trk("x", 100), _trk("x", 200)) == "device_tracker.icloud"
    # iCloud3 updated its state later, but with an older location.
    assert use(_trk("x", 200), _trk("x", 300, last_timestamp=100)) == "device_tracker.app"
    assert use(_trk("x", 200), _trk("x", 300, last_timestamp="250")) == "device_tracker.icloud"
    assert use(_trk("unavailable", 900), _trk("x", 100)) == "device_tracker.icloud"
    assert use(_trk("unknown", 900), None) is None
    assert router.phone_trackers({"tracker": "device_tracker.old"}) == ["device_tracker.old"]
    assert router.phone_trackers({"trackers": [], "tracker": None}) == []


def test_several_trackers_decide_site_and_time_zone():
    h = _two_trackers(_trk("Home", 100), _trk("Cabin Place", 200))
    phone = {"notify_service": "x", "groups": ["g"], "start": "22:00:00", "end": "08:00:00", "tz": None,
             "trackers": ["device_tracker.app", "device_tracker.icloud"]}
    store = {"groups": {}, "speakers": {}, "sites": STORE["sites"], "phones": {"p": phone}}
    route = lambda s: asyncio.run(router.async_route(h, store, {"dry_run": True}, {"message": "m", "target": "g", "site": [s]}))
    assert route("a") == ["p: away"]
    assert route("b") == ["p: silent (America/Chicago)"]


def _lookup_route(monkeypatch, answer, lookup=True, tracker=("not_home", {"latitude": 39.768, "longitude": -86.158}), **call):
    asked = []
    async def fetch(hass, lat, lon):
        asked.append((lat, lon)); return answer
    monkeypatch.setattr(router, "async_fetch_tz", fetch)
    store = {"groups": {}, "speakers": {}, "sites": STORE["sites"], "phones": {"ipad": {
        "notify_service": "x", "groups": ["g"], "start": "22:00:00", "end": "08:00:00", "tz": "America/Chicago",
        "tracker": "device_tracker.ipad"}}}
    h = _device_hass(tracker)
    out = [asyncio.run(router.async_route(h, store, {"dry_run": True, "time_zone_lookup": lookup},
                                          {"message": "m", "target": "g", **call})) for _ in range(2)]
    return out[-1], asked


def test_public_lookup_gives_the_zone_away_from_sites(monkeypatch):
    monkeypatch.setattr(router, "_TZ_CACHE", {})
    out, asked = _lookup_route(monkeypatch, "America/New_York")
    assert out == ["ipad: deliver (America/New_York)"]
    assert asked == [(39.8, -86.2)]  # rounded, and asked once for two alerts


def test_public_lookup_is_only_used_when_needed(monkeypatch):
    monkeypatch.setattr(router, "_TZ_CACHE", {})
    assert _lookup_route(monkeypatch, "America/New_York", lookup=False) == (["ipad: silent"], [])
    assert _lookup_route(monkeypatch, "America/New_York", priority="critical") == (["ipad: deliver"], [])
    assert _lookup_route(monkeypatch, "America/New_York", tracker=("Cabin Place", {"latitude": 10, "longitude": 0}))[1] == []
    assert _lookup_route(monkeypatch, "America/New_York", tracker=("not_home", {})) == (["ipad: silent"], [])


def test_failed_public_lookup_falls_back_and_is_retried(monkeypatch):
    monkeypatch.setattr(router, "_TZ_CACHE", {})
    for bad in (None, "Not/AZone"):
        out, asked = _lookup_route(monkeypatch, bad)
        assert out == ["ipad: silent"] and len(asked) == 2


def test_options_update_listener_is_a_coroutine():
    # A plain function makes Home Assistant raise before it saves the options.
    src = (root / "__init__.py").read_text()
    assert "add_update_listener(_options_updated)" in src and "async def _options_updated(" in src


def test_time_zones_for_the_settings_page(monkeypatch):
    monkeypatch.setattr(router, "_TZ_CACHE", {})
    async def fetch(hass, lat, lon): return "Asia/Tokyo"
    monkeypatch.setattr(router, "async_fetch_tz", fetch)
    store = {"sites": STORE["sites"], "phones": {"p": {"tz": "America/Chicago", "tracker": "device_tracker.ipad"},
                                                 "plain": {"tz": None}}}
    zones = lambda tracker, **o: asyncio.run(router.async_time_zones(_device_hass(tracker), store, o))
    z = zones(("Home", {}))
    assert z["p"] == {"detected": "America/New_York", "source": "site", "default": "America/Chicago"}
    assert z["plain"] == {"detected": None, "source": None, "default": "UTC"}
    away = ("not_home", {"latitude": 35, "longitude": 139})
    assert zones(away)["p"]["detected"] is None
    assert zones(away, time_zone_lookup=True)["p"] == {"detected": "Asia/Tokyo", "source": "lookup", "default": "America/Chicago"}
