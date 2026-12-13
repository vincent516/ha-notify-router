# Notification Router for Home Assistant

One action to notify groups of mobile devices (phones and tablets) and speakers, with:

- **Groups** you manage at runtime (no YAML): send to `household`, `adults`, etc.
- **Per-device quiet hours** in each mobile device's own time zone (IANA zones, DST handled).
  Normal priority arrives silently (iOS passive) instead of being suppressed;
  time-sensitive and critical are never silenced.
- **Voice announcements** on speakers (`notify.*` entities) with a shared quiet window.
- **Sites**: a site is a named place (a zone plus a time zone), for example a second home or an office.
  Speakers belong to a site and follow its time zone for quiet hours. An alert with `site: [home]`
  reaches only people at that site and speakers in it, and speakers stay quiet if nobody is there.
  Omit `site` (security alerts) to reach everyone. `if_nobody_there: everyone` is the fallback.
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
  site: [home]
```
Manage config with `notify_router.save_phone / remove_phone / save_speaker / remove_speaker /
save_group / remove_group / save_site / remove_site` (all have forms under Developer tools → Actions), or put them
on a dashboard as buttons.

## Status
v0.5: activity log, settings page, sites, backend and services. Early release; please report issues.

## Settings page
The integration adds a **Notification Router** entry to the sidebar (admins only) with a recent-activity log, forms for mobile devices and
their quiet hours, groups, speakers, sites, global options and a test sender. No YAML or scripts needed.


## Suspending voice

Voice announcements can be paused per site from the settings page (Sites → Suspend voice) or with `notify_router.suspend_voice` (`site_id`, optional `minutes`; omit for until resumed) and `notify_router.resume_voice`. Critical alerts are still spoken.

## Extra presence sensors

A site normally counts as occupied when a tracked person is in its zone. Add motion, occupancy or door `binary_sensor`s to a site (Sites → Edit) and it also counts as occupied while any of them is on, or changed within the last N minutes (default 30). This covers guests without a tracked phone. It affects speakers only; phones still follow their person.


Sites can also count mobile devices as presence: add `device_tracker` entities (mobile app or iCloud3) under Sites → Edit → Mobile devices that count as presence. The site is occupied while any of them is in the site's zone. Device and entity pickers on the settings page filter as you type.

## Notify radius

A site's push notifications go to people inside its zone. Set a **notify radius** on the site (in miles, measured from the zone center) and people within that distance also receive them, without enlarging the zone itself. It applies to mobile devices only; speakers still require someone inside the zone.
