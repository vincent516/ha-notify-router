"""Constants for Notification Router."""
DOMAIN = "notify_router"
STORAGE_KEY = "notify_router.config"
STORAGE_VERSION = 1

CONF_QUIET_ENABLED = "quiet_enabled"
CONF_VOICE_START = "voice_quiet_start"
CONF_VOICE_END = "voice_quiet_end"
CONF_DRY_RUN = "dry_run"

DEFAULTS = {
    CONF_QUIET_ENABLED: True,
    CONF_VOICE_START: "22:00:00",
    CONF_VOICE_END: "08:00:00",
    CONF_DRY_RUN: False,
}

PRIORITIES = ["critical", "time_sensitive", "normal", "low"]
CHANNELS = ["push", "voice", "both"]
QUIET_BEHAVIORS = ["deliver", "silent", "drop"]
