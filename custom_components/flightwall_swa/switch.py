"""Explicitly opt in to managing the Mini's Sync schedule."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.runtime_data.wall:
        async_add_entities([BroadcastSwitch(entry.runtime_data)])


class BroadcastSwitch(CoordinatorEntity, SwitchEntity):
    _attr_name = "SWA broadcast"
    _attr_icon = "mdi:broadcast"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.config_entry.entry_id + "_broadcast"

    @property
    def available(self):
        # Stop must still work during a calendar outage.
        return True

    @property
    def is_on(self):
        return self.coordinator.broadcasting

    async def async_turn_on(self, **kwargs):
        await self.coordinator.set_broadcast(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.coordinator.set_broadcast(False)
        self.async_write_ha_state()
