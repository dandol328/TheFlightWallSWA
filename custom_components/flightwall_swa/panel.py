"""Register the sidebar with the actual entity IDs assigned by HA."""

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.helpers import entity_registry as er

from . import DOMAIN

URL = "/flightwall_swa_static/panel.js"


async def register(hass, entry):
    flag = DOMAIN + "_static_registered"
    if not hass.data.get(flag):
        await hass.http.async_register_static_paths([
            StaticPathConfig(URL, str(Path(__file__).with_name("panel.js")), False)
        ])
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
        module_url=URL + "?v=0.3.0", config={"entities": entities},
    )
