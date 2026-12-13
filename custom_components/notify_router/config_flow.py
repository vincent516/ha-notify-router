"""Config and options flow."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (CONF_DRY_RUN, CONF_QUIET_ENABLED, CONF_VOICE_END,
                    CONF_VOICE_START, DEFAULTS, DOMAIN)


def _schema(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_QUIET_ENABLED, default=d[CONF_QUIET_ENABLED]): bool,
        vol.Required(CONF_VOICE_START, default=d[CONF_VOICE_START]): selector.TimeSelector(),
        vol.Required(CONF_VOICE_END, default=d[CONF_VOICE_END]): selector.TimeSelector(),
        vol.Required(CONF_DRY_RUN, default=d[CONF_DRY_RUN]): bool,
    })


class NotifyRouterFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Notification Router", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(DEFAULTS))

    @staticmethod
    @callback
    def async_get_options_flow(entry):
        return NotifyRouterOptions()


class NotifyRouterOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema({**DEFAULTS, **self.config_entry.options}))
