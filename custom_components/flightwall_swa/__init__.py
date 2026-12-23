"""Home Assistant integration for a Southwest pilot schedule."""

from homeassistant.const import Platform

DOMAIN = "flightwall_swa"
PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.TEXT]


async def async_setup_entry(hass, entry):
    from .coordinator import ScheduleCoordinator

    entry.runtime_data = coordinator = ScheduleCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if "frontend" in hass.config.components:
        from .panel import register

        await register(hass, entry)
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if "frontend" in hass.config.components:
        from homeassistant.components import frontend

        frontend.async_remove_panel(hass, "flight-wall-swa")
    return True
