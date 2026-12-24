"""Config and options flow."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (CONF_ACTIVITY_CHARS, CONF_ACTIVITY_LIMIT, CONF_ACTIVITY_SHOWN, CONF_DRY_RUN,
                    CONF_IF_NOBODY, CONF_NIGHT_END, CONF_NIGHT_START, CONF_PHONE_END,
                    CONF_PHONE_START, CONF_PRESENCE_MINUTES, CONF_QB_CRITICAL, CONF_QB_NORMAL,
                    CONF_QB_TIME_SENSITIVE, CONF_QUIET_ENABLED, CONF_TZ_LOOKUP, CONF_VOICE_END, CONF_VOICE_START,
                    DEFAULTS, DOMAIN, IF_NOBODY, QUIET_BEHAVIORS)


def _choice(options):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=options, mode=selector.SelectSelectorMode.DROPDOWN))


def _num(lo, hi, unit=None):
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=lo, max=hi, step=1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement=unit))


def _schema(d: dict) -> vol.Schema:
    t = selector.TimeSelector
    return vol.Schema({
        vol.Required(CONF_QUIET_ENABLED, default=d[CONF_QUIET_ENABLED]): bool,
        vol.Required(CONF_VOICE_START, default=d[CONF_VOICE_START]): t(),
        vol.Required(CONF_VOICE_END, default=d[CONF_VOICE_END]): t(),
        vol.Required(CONF_QB_CRITICAL, default=d[CONF_QB_CRITICAL]): _choice(QUIET_BEHAVIORS),
        vol.Required(CONF_QB_TIME_SENSITIVE, default=d[CONF_QB_TIME_SENSITIVE]): _choice(QUIET_BEHAVIORS),
        vol.Required(CONF_QB_NORMAL, default=d[CONF_QB_NORMAL]): _choice(QUIET_BEHAVIORS),
        vol.Required(CONF_PHONE_START, default=d[CONF_PHONE_START]): t(),
        vol.Required(CONF_PHONE_END, default=d[CONF_PHONE_END]): t(),
        vol.Required(CONF_PRESENCE_MINUTES, default=d[CONF_PRESENCE_MINUTES]): _num(1, 1440, "min"),
        vol.Required(CONF_IF_NOBODY, default=d[CONF_IF_NOBODY]): _choice(IF_NOBODY),
        vol.Required(CONF_NIGHT_START, default=d[CONF_NIGHT_START]): t(),
        vol.Required(CONF_NIGHT_END, default=d[CONF_NIGHT_END]): t(),
        vol.Required(CONF_ACTIVITY_LIMIT, default=d[CONF_ACTIVITY_LIMIT]): _num(1, 1000),
        vol.Required(CONF_ACTIVITY_SHOWN, default=d[CONF_ACTIVITY_SHOWN]): _num(1, 200),
        vol.Required(CONF_ACTIVITY_CHARS, default=d[CONF_ACTIVITY_CHARS]): _num(20, 1000),
        vol.Required(CONF_TZ_LOOKUP, default=d[CONF_TZ_LOOKUP]): bool,
        vol.Required(CONF_DRY_RUN, default=d[CONF_DRY_RUN]): bool,
    })


def _clean(user_input: dict) -> dict:
    """NumberSelector returns floats; the options are whole numbers."""
    ints = (CONF_PRESENCE_MINUTES, CONF_ACTIVITY_LIMIT, CONF_ACTIVITY_SHOWN, CONF_ACTIVITY_CHARS)
    return {k: (int(v) if k in ints else v) for k, v in user_input.items()}


class NotifyRouterFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title="Notification Router", data={}, options=_clean(user_input))
        return self.async_show_form(step_id="user", data_schema=_schema(DEFAULTS))

    @staticmethod
    @callback
    def async_get_options_flow(entry):
        return NotifyRouterOptions()


class NotifyRouterOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        return self.async_show_form(
            step_id="init", data_schema=_schema({**DEFAULTS, **self.config_entry.options}))
