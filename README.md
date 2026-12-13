# Notification Router for Home Assistant

One action to notify groups of phones and speakers, with:

- **Groups** you manage at runtime (no YAML): send to `household`, `adults`, etc.
- **Per-phone quiet hours** in the phone's own time zone (IANA zones, DST handled).
  Normal and low priority arrive silently (iOS passive) instead of being suppressed;
  time-sensitive and critical are never silenced.
- **Voice announcements** on speakers (`notify.*` entities) with a shared quiet window.
- **Presence filtering**: `site: zone.home` only notifies people currently in that zone
  (appliance alerts for the house you're in); omit `site` for security alerts to reach everyone.
- **Dry run** option that logs decisions without sending.

## Install
HACS → Custom repositories → add this repo as *Integration* → install → restart →
Settings → Devices & services → Add integration → *Notification Router*.

## Use
```yaml
action: notify_router.send
data:
  title: Dishwasher
  message: Cycle complete
  target: household
  channel: both
  site: zone.home
```
Manage config with `notify_router.save_phone / remove_phone / save_speaker / remove_speaker /
save_group / remove_group` (all have forms under Developer tools → Actions), or put them
on a dashboard as buttons.

## Status
v0.1: backend and services. Not yet tested on a live instance; a sidebar panel is planned.
