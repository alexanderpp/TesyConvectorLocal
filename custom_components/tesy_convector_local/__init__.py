"""Set up the local TESY convector integration."""

from datetime import timedelta
import logging

from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .tesy_convector import TesyConvector, TesyError

PLATFORMS = [Platform.CLIMATE]


class TesyCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=30),
        )
        self.client = TesyConvector(entry.data["ip_address"], async_get_clientsession(hass))

    async def _async_update_data(self):
        try:
            return await self.client.get_status()
        except TesyError as err:
            raise UpdateFailed(str(err)) from err


async def async_setup_entry(hass, entry):
    coordinator = TesyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
