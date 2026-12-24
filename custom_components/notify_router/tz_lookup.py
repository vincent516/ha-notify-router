"""Public time zone lookup (Open-Meteo), for devices away from every site."""
from __future__ import annotations

import asyncio
import logging

from .const import TZ_LOOKUP_TIMEOUT, TZ_LOOKUP_URL

_LOGGER = logging.getLogger(__name__)


async def async_fetch_tz(hass, lat: float, lon: float) -> str | None:
    """The IANA time zone at already rounded coordinates, or None."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    try:
        async with asyncio.timeout(TZ_LOOKUP_TIMEOUT):
            async with async_get_clientsession(hass).get(TZ_LOOKUP_URL, params={
                    "latitude": str(lat), "longitude": str(lon), "timezone": "auto"}) as resp:
                resp.raise_for_status()
                return (await resp.json()).get("timezone")
    except Exception as err:  # noqa: BLE001 - never block an alert
        # No coordinates in the log.
        _LOGGER.warning("Time zone lookup failed: %s", type(err).__name__)
        return None
