"""Status sensor so dashboards can show the current configuration."""
from __future__ import annotations

from copy import deepcopy

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DEFAULTS, DOMAIN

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
        return deepcopy({
            "groups": self._data["groups"],
            "phones": self._data["phones"],
            "speakers": self._data["speakers"],
            "sites": self._data["sites"],
            "activity": list(reversed(self._data.get("activity", [])))[:50],
            "options": {**DEFAULTS, **self._entry.options},
        })
