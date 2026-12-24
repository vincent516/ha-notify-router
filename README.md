# Notification Router for Home Assistant

One action to notify groups of mobile devices (phones and tablets) and speakers, with:

- **Groups** you manage at runtime (no YAML): send to `household`, `adults`, etc.
- **Per-device quiet hours** in each mobile device's own time zone (IANA zones, DST handled).
  Normal priority arrives silently (iOS passive) instead of being suppressed;
  time-sensitive and critical are never silenced.
- **Voice announcements** on speakers (`notify.*` entities) with a global quiet window that each site can override.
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
v0.13: the settings page shows each device's detected and default time zone. v0.12: optional online time zone lookup. v0.11: several trackers per device, for example the mobile app and iCloud3. v0.10: quiet hours use the time zone where the device is. v0.9: site alerts follow each device's own location. v0.8: configurable quiet behavior, per-site voice hours, iOS/Android payloads, night escalation. Early release; please report issues.

## Settings page
The integration adds a **Notification Router** entry to the sidebar (admins only) with a recent-activity log, forms for mobile devices and
their quiet hours, groups, speakers, sites, global options and a test sender. No YAML or scripts needed.


## Suspending voice

Voice announcements can be paused per site from the settings page (Sites → Suspend voice) or with `notify_router.suspend_voice` (`site_id`, optional `minutes`; omit for until resumed) and `notify_router.resume_voice`. Critical alerts are still spoken.

## Extra presence sensors

A site normally counts as occupied when a tracked person is in its zone. Add motion, occupancy or door `binary_sensor`s to a site (Sites → Edit) and it also counts as occupied while any of them is on, or changed within the last N minutes (default 30). This covers guests without a tracked phone. It affects speakers only; phones follow their own location (see below).


Sites can also count mobile devices as presence: add `device_tracker` entities (mobile app or iCloud3) under Sites → Edit → Mobile devices that count as presence. The site is occupied while any of them is in the site's zone. Device and entity pickers on the settings page filter as you type.

## Device location

Give each mobile device its own `device_tracker` (Mobile devices → Edit → Device tracker) and site alerts follow the
device, not its owner: a tablet left at the cabin gets the cabin's alerts while its owner's phone gets the ones from home.
Without a tracker, or while the tracker is unavailable, the device follows its assigned person.

A device can have several trackers, for example the mobile app and iCloud3. The one with the most recent location is
used, and one that is unavailable is skipped.

### Time zone

A device with a tracker also has its quiet hours in the time zone where it is. That is the time zone of the site it is at,
otherwise the one its companion app reports: the *Geocoded Location* sensor on iOS, or *Current Time Zone* on Android
(enable it if it is disabled). If neither is known, the time zone set on the device is used.

Turn on **Look up a device's time zone online** under Global options to find the zone from the device's coordinates
instead, with no app sensor needed. It is off by default because it sends the device's location, rounded to one decimal
(about 11 km), to [Open-Meteo](https://open-meteo.com) (free for non-commercial use, no key). It is asked only for a
device away from every site, once per rounded spot, for alerts that quiet hours can change and while the settings page is open. If it fails, the
time zone set on the device is used. Near a time zone border the rounding can pick the neighboring zone.

The Mobile devices table on the settings page shows the time zone detected for each device right now, how it is known,
and its default.

## Notify radius

A site's push notifications go to devices inside its zone. Set a **notify radius** on the site (in miles, measured from the zone center) and devices within that distance also receive them, without enlarging the zone itself. It applies to mobile devices only; speakers still require someone inside the zone.

## Options (v0.8)

Everything below is under **Global options** on the settings page (or Settings, Devices and services, Notification Router, Configure). Nothing is hardcoded:

- **Quiet-hour behavior per priority**: `deliver`, `silent` or `drop` for critical, time-sensitive and normal alerts. A call can still override it with `quiet_behavior`.
- **Voice quiet hours**: a global window, plus an optional window per site (Sites, Edit). Equal start and end means never quiet.
- **Platform per mobile device** (`ios`, `android`, `other`). iOS gets interruption levels and the critical sound; Android gets `priority: high`, `ttl: 0` and notification channels (`alarm_stream` for critical, a low-importance `notify_router_quiet` channel for silent); `other` adds nothing. Existing devices stay `ios`.
- **Defaults for new items**: quiet hours for new mobile devices, minutes a presence sensor keeps a site occupied, and the default `if_nobody_there`.
- **`if_nobody_there`**: `drop`, `everyone` (the whole group) or `nearest` (only the group member closest to the site; falls back to everyone when no one has a location; speakers treat it as drop).
- **Night window and `escalate_at_night`**: send with `escalate_at_night: true` and the alert is raised to critical while the site's local time is inside the night window (default 23:00-06:00).
- **Activity log**: entries kept, entries shown on the status sensor, and message characters kept. The sensor also trims the list to stay under Home Assistant's 16 KB attribute limit.
