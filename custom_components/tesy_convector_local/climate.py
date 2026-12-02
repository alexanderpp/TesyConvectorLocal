"""Thermostat for a locally connected TESY convector."""

import math

from homeassistant.components.climate import (
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_NONE,
    PRESET_SLEEP,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DOMAIN
from .tesy_convector import TesyError


PRESET_TO_MODE = {
    PRESET_NONE: "heating",
    PRESET_COMFORT: "comfort",
    PRESET_ECO: "eco",
    PRESET_SLEEP: "sleep",
    "program": "program",
}
MODE_TO_PRESET = {mode: preset for preset, mode in PRESET_TO_MODE.items()}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([TesyConvectorClimate(entry)])


class TesyConvectorClimate(CoordinatorEntity, ClimateEntity):
    _attr_name = "Tesy Convector"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = list(PRESET_TO_MODE)
    _attr_min_temp = 10
    _attr_max_temp = 30
    _attr_target_temperature_step = 1

    def __init__(self, entry):
        super().__init__(entry.runtime_data)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="TESY",
            name=entry.title,
        )
        self._sensor = entry.data.get("temperature_entity")

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self._sensor:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._sensor], self._sensor_changed)
            )

    @callback
    def _sensor_changed(self, event):
        self.async_write_ha_state()

    @property
    def hvac_mode(self):
        return HVACMode.HEAT if self.coordinator.data.on else HVACMode.OFF

    @property
    def preset_mode(self):
        return MODE_TO_PRESET.get(self.coordinator.data.mode)

    @property
    def extra_state_attributes(self):
        return {"device_mode": self.coordinator.data.mode}

    @property
    def supported_features(self):
        features = (
            ClimateEntityFeature.TURN_OFF | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.PRESET_MODE
        )
        if self.coordinator.data.target is not None:
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        return features

    @property
    def native_target_temperature(self):
        return self.coordinator.data.target

    @property
    def native_current_temperature(self):
        if not self._sensor or (state := self.hass.states.get(self._sensor)) is None:
            return None
        try:
            unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
            value = TemperatureConverter.convert(float(state.state), unit, UnitOfTemperature.CELSIUS)
        except (TypeError, ValueError, HomeAssistantError):
            return None
        return value if math.isfinite(value) else None

    # Home Assistant used these names before introducing native climate units.
    if not hasattr(ClimateEntity, "native_temperature_unit"):
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
        target_temperature = native_target_temperature
        current_temperature = native_current_temperature

    async def _command(self, request):
        try:
            await request
        except TesyError as err:
            await self.coordinator.async_request_refresh()
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_set_hvac_mode(self, hvac_mode):
        await self._command(self.coordinator.client.set_power(hvac_mode == HVACMode.HEAT))

    async def async_set_preset_mode(self, preset_mode):
        await self._command(self.coordinator.client.set_mode(PRESET_TO_MODE[preset_mode]))

    async def async_set_temperature(self, **kwargs):
        await self._command(self.coordinator.client.set_temperature(kwargs[ATTR_TEMPERATURE]))
