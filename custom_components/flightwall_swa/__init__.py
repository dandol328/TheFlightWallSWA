"""Home Assistant integration for a Southwest pilot schedule."""

from homeassistant.const import Platform
from homeassistant.helpers import entity_registry as er

DOMAIN = "flightwall_swa"
PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.TEXT]


def _platforms(coordinator):
    # The settings may already have changed when unloading the old coordinator.
    return [*PLATFORMS, Platform.CALENDAR] if coordinator.sync_calendar else PLATFORMS


async def async_setup_entry(hass, entry):
    from .coordinator import ScheduleCoordinator

    entry.runtime_data = coordinator = ScheduleCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    if not coordinator.sync_calendar:
        # Remove only our own previously enabled calendar from HA's calendar list.
        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id(
            Platform.CALENDAR, DOMAIN, f"{entry.entry_id}_flights"
        )
        if entity_id:
            registry.async_remove(entity_id)
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(coordinator))
    if "frontend" in hass.config.components:
        from .panel import register

        await register(hass, entry)
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(
        entry, _platforms(entry.runtime_data)
    ):
        return False
    if "frontend" in hass.config.components:
        from homeassistant.components import frontend

        frontend.async_remove_panel(hass, "flight-wall-swa")
    return True
