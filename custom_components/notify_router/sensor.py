"""Status sensor so dashboards can show the current configuration."""
from __future__ import annotations

from copy import deepcopy

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import (CONF_ACTIVITY_SHOWN, DEFAULTS, DOMAIN, IF_NOBODY, PLATFORMS,
                    QUIET_BEHAVIORS, SUSPEND_MINUTES)
from .router import fit_activity

SIGNAL = "notify_router_updated"


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RouterSensor(entry, hass.data[DOMAIN][entry.entry_id])])


class RouterSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Notification Router configuration"
    _attr_icon = "mdi:bell-cog"
    _attr_should_poll = False

    def __init__(self, entry, data):
        self._data = data
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_config"

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self._refresh))

    @callback
    def _refresh(self):
        self.async_write_ha_state()

    @property
    def native_value(self):
        return len(self._data["phones"]) + len(self._data["speakers"])

    @property
    def extra_state_attributes(self):
        # Copies, not the live dicts: the store is mutated in place, and Home
        # Assistant skips a state update when the new attributes compare equal
        # to the old ones (which would then be the same, already-mutated dict).
        opts = {**DEFAULTS, **self._entry.options}
        return deepcopy({
            "groups": self._data["groups"],
            "phones": self._data["phones"],
            "speakers": self._data["speakers"],
            "sites": self._data["sites"],
            # Newest first, limited by count and by the 16 KB attribute budget.
            "activity": fit_activity(self._data.get("activity", []), int(opts[CONF_ACTIVITY_SHOWN])),
            "options": opts,
            # Single source of truth for the settings page.
            "constants": {"suspend_minutes": SUSPEND_MINUTES, "platforms": PLATFORMS,
                          "quiet_behaviors": QUIET_BEHAVIORS, "if_nobody_there": IF_NOBODY},
        })
