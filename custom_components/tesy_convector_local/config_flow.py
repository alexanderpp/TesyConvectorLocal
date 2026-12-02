"""Configure and test a local TESY convector."""

from ipaddress import IPv4Address

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import DOMAIN
from .tesy_convector import TesyConvector, TesyError

SCHEMA = vol.Schema({
    vol.Required("ip_address"): str,
    vol.Optional("temperature_entity"): EntitySelector(EntitySelectorConfig(domain="sensor")),
})


class TesyConvectorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return await self._configure("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._configure("reconfigure", user_input)

    async def _configure(self, step, user_input):
        entry = self._get_reconfigure_entry() if step == "reconfigure" else None
        errors = {}
        if user_input is not None:
            try:
                host = str(IPv4Address(user_input["ip_address"].strip()))
            except ValueError:
                errors["ip_address"] = "invalid_ip"
            else:
                if any(
                    existing.data.get("ip_address") == host and existing != entry
                    for existing in self._async_current_entries()
                ):
                    return self.async_abort(reason="already_configured")
                try:
                    await TesyConvector(host, async_get_clientsession(self.hass)).get_status()
                except TesyError:
                    errors["base"] = "cannot_connect"
                else:
                    data = {**user_input, "ip_address": host}
                    if entry:
                        return self.async_update_reload_and_abort(entry, data=data, unique_id=host)
                    await self.async_set_unique_id(host)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title="Tesy Convector", data=data)
        values = user_input if user_input is not None else (entry.data if entry else {})
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(SCHEMA, values),
            errors=errors,
        )
