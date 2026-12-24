"""Constants for Notification Router.

Every tunable default lives here, once. The settings page and the options form
read the effective values from the integration's options, so nothing is
duplicated in the panel or in the services.
"""
DOMAIN = "notify_router"
STORAGE_KEY = "notify_router.config"
STORAGE_VERSION = 1

CONF_QUIET_ENABLED = "quiet_enabled"
CONF_VOICE_START = "voice_quiet_start"
CONF_VOICE_END = "voice_quiet_end"
CONF_DRY_RUN = "dry_run"
CONF_QB_CRITICAL = "quiet_critical"
CONF_QB_TIME_SENSITIVE = "quiet_time_sensitive"
CONF_QB_NORMAL = "quiet_normal"
CONF_PHONE_START = "phone_quiet_start"
CONF_PHONE_END = "phone_quiet_end"
CONF_PRESENCE_MINUTES = "presence_minutes"
CONF_IF_NOBODY = "if_nobody_there"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_ACTIVITY_LIMIT = "activity_limit"
CONF_ACTIVITY_SHOWN = "activity_shown"
CONF_ACTIVITY_CHARS = "activity_message_chars"
CONF_TZ_LOOKUP = "time_zone_lookup"

DEFAULTS = {
    CONF_QUIET_ENABLED: True,
    CONF_VOICE_START: "22:00:00",
    CONF_VOICE_END: "08:00:00",
    CONF_DRY_RUN: False,
    # What happens to each priority during quiet hours (deliver, silent, drop).
    CONF_QB_CRITICAL: "deliver",
    CONF_QB_TIME_SENSITIVE: "deliver",
    CONF_QB_NORMAL: "silent",
    # Defaults applied to newly added mobile devices and sites.
    CONF_PHONE_START: "22:00:00",
    CONF_PHONE_END: "08:00:00",
    CONF_PRESENCE_MINUTES: 30,
    # What to do when nobody is at the site: drop, everyone or nearest.
    CONF_IF_NOBODY: "drop",
    # Window used by escalate_at_night (site local time).
    CONF_NIGHT_START: "23:00:00",
    CONF_NIGHT_END: "06:00:00",
    # Activity log: entries kept, entries shown on the status sensor, characters of message kept.
    CONF_ACTIVITY_LIMIT: 100,
    CONF_ACTIVITY_SHOWN: 50,
    CONF_ACTIVITY_CHARS: 200,
    # Ask Open-Meteo for the time zone of a device away from every site. Off by
    # default: it sends the device's approximate location to an outside service.
    CONF_TZ_LOOKUP: False,
}

PRIORITIES = ["critical", "time_sensitive", "normal"]
CHANNELS = ["push", "voice", "both"]
QUIET_BEHAVIORS = ["deliver", "silent", "drop"]
IF_NOBODY = ["drop", "everyone", "nearest"]
PLATFORMS = ["ios", "android", "other"]
DEFAULT_PLATFORM = "ios"

QB_OPTION = {"critical": CONF_QB_CRITICAL, "time_sensitive": CONF_QB_TIME_SENSITIVE,
             "normal": CONF_QB_NORMAL}

# Durations offered by "Suspend voice" on the settings page (minutes; 0 = until resumed).
SUSPEND_MINUTES = [60, 240, 480, 1440, 4320, 0]

# Android notification channels used for quiet and critical pushes.
ANDROID_QUIET_CHANNEL = "notify_router_quiet"
ANDROID_CRITICAL_CHANNEL = "alarm_stream"

# Home Assistant stores at most 16 KB of state attributes; keep the status sensor under it.
MAX_ATTRIBUTE_BYTES = 15000

# Attributes in which the companion apps report the device's IANA time zone (iOS, Android).
TIME_ZONE_ATTRIBUTES = ("Time Zone", "time_zone_id")

# Public time zone lookup. Coordinates are rounded to this many decimals (about
# 11 km) before they leave Home Assistant, and each rounded spot is asked for once.
TZ_LOOKUP_URL = "https://api.open-meteo.com/v1/forecast"
TZ_LOOKUP_DECIMALS = 1
TZ_LOOKUP_TIMEOUT = 5
