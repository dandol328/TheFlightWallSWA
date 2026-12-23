"""Persistent manual flights for the factory display."""

from homeassistant.components.text import TextEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.data.get("cloud"):
        async_add_entities([ManualFlight(entry.runtime_data)])


class ManualFlight(CoordinatorEntity, TextEntity):
    _attr_name = "SWA manual flight"
    _attr_native_min = 0
    _attr_native_max = 64
    _attr_icon = "mdi:airplane"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.config_entry.entry_id + "_manual"

    @property
    def native_value(self):
        return self.coordinator.config_entry.data.get("manual", "")

    async def async_set_value(self, value):
        try:
            await self.coordinator.set_manual(value)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from None
        self.async_write_ha_state()
