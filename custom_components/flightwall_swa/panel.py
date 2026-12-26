"""Register the sidebar with the actual entity IDs assigned by HA."""

from pathlib import Path

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant.components import websocket_api

from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.helpers import entity_registry as er

from . import DOMAIN
from .cloud import DROP_MINUTES, WallError

URL = "/flightwall_swa_static/panel.js"


async def register(hass, entry):
    flag = DOMAIN + "_static_registered"
    if not hass.data.get(flag):
        await hass.http.async_register_static_paths([
            StaticPathConfig(URL, str(Path(__file__).with_name("panel.js")), False)
        ])
        websocket_api.async_register_command(hass, save_settings)
        hass.data[flag] = True
    registry = er.async_get(hass)
    entities = {
        name: registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{name}")
        for name, domain in (
            ("schedule", "sensor"), ("status", "sensor"),
            ("broadcast", "switch"), ("manual", "text"),
        )
    }
    await async_register_panel(
        hass, frontend_url_path="flight-wall-swa", webcomponent_name="flight-wall-swa",
        sidebar_title="Flight Wall", sidebar_icon="mdi:airplane",
        module_url=URL + "?v=0.6.1",
        config={
            "entities": entities, "entry_id": entry.entry_id,
            "sync_calendar": entry.data.get("sync_calendar", False),
            "drop_minutes": entry.data.get("drop_minutes", 30),
            "interval": entry.data.get("interval", 2),
            "recheck": entry.data.get("recheck", 600),
        },
    )


@websocket_api.websocket_command({
    vol.Required("type"): "flightwall_swa/settings",
    vol.Required("entry_id"): str,
    vol.Optional("drop_minutes"): vol.In(DROP_MINUTES),
    vol.Required("interval"): vol.All(int, vol.Range(min=1, max=30)),
    vol.Required("recheck"): vol.All(int, vol.Range(min=60, max=3600)),
    vol.Optional("url", default=""): str,
    vol.Optional("disconnect", default=False): bool,
    vol.Optional("sync_calendar"): bool,
    vol.Optional("api_key", default=""): str,
    vol.Optional("user_id", default=""): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def save_settings(hass, connection, msg):
    """Never return saved secrets or raw network exceptions."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if not entry or entry.domain != DOMAIN or not getattr(entry, "runtime_data", None):
        connection.send_error(msg["id"], "not_loaded", "Reload Flight Wall and try again.")
        return
    try:
        reload_needed = await entry.runtime_data.update_settings(msg)
    except WallError as exc:
        connection.send_error(msg["id"], str(exc), "Could not save Flight Wall settings.")
        return
    connection.send_result(msg["id"], {"reload": reload_needed})
    if reload_needed:
        hass.config_entries.async_schedule_reload(entry.entry_id)
