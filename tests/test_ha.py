"""Exercise the actual HA config flow, coordinator, entities and switch offline."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.helpers.template import Template

DOMAIN = "flightwall_swa"


class HomeAssistantTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        (Path(self.tmp.name) / "custom_components").symlink_to(
            Path(__file__).resolve().parents[1] / "custom_components"
        )
        hass = self.hass = core.HomeAssistant(self.tmp.name)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        await loader.async_get_custom_components(hass)
        await bootstrap.async_load_base_functionality(hass)
        await hass.async_start()
        self.addAsyncCleanup(hass.async_stop)

    async def test_setup(self):
        for module in ("config_flow", "coordinator"):
            self.enterContext(
                patch(
                    f"custom_components.flightwall_swa.{module}.async_get_clientsession"
                )
            )
        flow = self.hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        self.assertEqual(step["step_id"], "user")
        result = await flow.async_configure(step["flow_id"], {})
        self.assertEqual(result["type"], "create_entry")
        entry = result["result"]
        await self.hass.async_block_till_done()
        states = self.hass.states
        self.assertEqual(states.get("sensor.swa_wall_status").state, "preview")
        self.assertEqual(states.get("sensor.swa_schedule").attributes["source"], "demo")
        self.assertIsNone(states.get("switch.swa_broadcast"))

        # Reconfigure using an iCloud feed, then simulate failure and recovery
        # after the user enables the switch. A failed read must never clear trips.
        ics = (
            b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//iCal//EN\r\n"
            b"BEGIN:VEVENT\r\nUID:pilot\r\nDTSTART;VALUE=DATE:20261221\r\n"
            b"DESCRIPTION:2048 HOU 22:30 CST ABQ 23:55 MST\r\n"
            b"END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with (
            patch(
                "custom_components.flightwall_swa.coordinator.download",
                return_value=ics,
            ) as download,
            patch(
                "custom_components.flightwall_swa.coordinator.dt_util.now",
                return_value=datetime.fromisoformat("2026-12-22T05:00Z"),
            ),
            patch("custom_components.flightwall_swa.cloud.Cloud.request", return_value=("r", [])),
            patch("custom_components.flightwall_swa.cloud.Cloud.sync", return_value="synced") as publish,
        ):
            step = await flow.async_init(
                DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
            )
            result = await flow.async_configure(
                step["flow_id"],
                {
                    "cloud": True, "api_key": "test", "user_id": "test",
                    "url": "webcal://p12-caldav.icloud.com/published/2/example",
                },
            )
            self.assertEqual(result["reason"], "reconfigure_successful")
            await self.hass.async_block_till_done()
            self.assertEqual(states.get("sensor.swa_schedule").state, "SWA2048")
            card = Path(__file__).resolve().parents[1] / "docs/dashboard.yaml"
            content = yaml.safe_load(
                await self.hass.async_add_executor_job(card.read_text)
            )["content"]
            text = Template(content, self.hass).async_render()
            self.assertIn("HOU 22:30 CST", text)
            self.assertIn("ABQ 23:55 MST", text)
            download.side_effect = ValueError("simulated outage")
            await entry.runtime_data.set_broadcast(True)
            self.assertEqual(
                states.get("sensor.swa_wall_status").state, "calendar_error"
            )
            self.assertEqual(states.get("sensor.swa_schedule").state, "unavailable")
            publish.assert_not_awaited()
            download.side_effect = None
            await entry.runtime_data.async_refresh()
            self.assertEqual(states.get("sensor.swa_wall_status").state, "synced")
            publish.assert_awaited_once_with(["SWA2048"])
            for value, expected in [
                ("+854", ["SWA854", "SWA2048"]),
                ("+WN1792", ["SWA854", "SWA1792", "SWA2048"]),
                ("-854", ["SWA1792", "SWA2048"]),
                ("", ["SWA2048"]),
            ]:
                await self.hass.services.async_call(
                    "text", "set_value",
                    {"entity_id": "text.swa_manual_flight", "value": value}, blocking=True,
                )
                publish.assert_awaited_with(expected)
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))

    async def test_cloud_manual(self):
        flow = self.hass.config_entries.flow
        with patch("custom_components.flightwall_swa.cloud.Cloud.request", return_value=("r", [])):
            step = await flow.async_init(DOMAIN, context={"source": "user"})
            result = await flow.async_configure(step["flow_id"], {
                "cloud": True, "api_key": "test", "user_id": "test", "interval": 3, "recheck": 300
            })
            await self.hass.async_block_till_done()
        self.assertEqual(result["type"], "create_entry")
        with patch("custom_components.flightwall_swa.cloud.Cloud.sync", return_value="synced") as sync:
            await self.hass.services.async_call(
                "switch", "turn_on", {"entity_id": "switch.swa_broadcast"}, blocking=True
            )
            sync.assert_awaited_once_with([])
            for value, expected in [("WN854", ["SWA854"]), ("", [])]:
                await self.hass.services.async_call(
                    "text", "set_value", {"entity_id": "text.swa_manual_flight", "value": value},
                    blocking=True,
                )
                sync.assert_awaited_with(expected)
        self.assertTrue(await self.hass.config_entries.async_unload(result["result"].entry_id))

    async def test_sidebar_settings(self):
        flow = self.hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(step["flow_id"], {})
        await self.hass.async_block_till_done()
        entry = result["result"]
        coordinator = entry.runtime_data
        msg = dict(interval=4, recheck=180, drop_minutes=15, api_key="test", user_id="test",
                   url="webcal://p12-caldav.icloud.com/published/2/example", disconnect=False)
        with (
            patch("custom_components.flightwall_swa.cloud.Cloud.request", return_value=("r", [])),
            patch("custom_components.flightwall_swa.coordinator.read_calendar", return_value=[]),
        ):
            self.assertTrue(await coordinator.update_settings(msg))
        self.assertTrue(entry.data["url"].startswith("https://"))
        with patch("custom_components.flightwall_swa.coordinator.read_calendar", return_value=[]):
            await self.hass.config_entries.async_reload(entry.entry_id)
            await self.hass.async_block_till_done()
        coordinator = entry.runtime_data
        with patch("custom_components.flightwall_swa.coordinator.read_calendar", return_value=[]):
            await coordinator.set_manual("+854")
        self.assertEqual(coordinator.cloud.drop_minutes, 15)
        self.assertEqual(coordinator.cloud.headers, {"x-api-key": "test", "x-user-id": "test"})
        original = dict(entry.data)
        from custom_components.flightwall_swa.cloud import WallError
        with self.assertRaisesRegex(WallError, "calendar"):
            await coordinator.update_settings(dict(msg, api_key="", user_id="", url="invalid"))
        self.assertEqual(entry.data, original)
        await coordinator.update_settings(dict(msg, api_key="", user_id="", url="", disconnect=True))
        self.assertEqual(entry.data["manual"], "SWA854")
        self.assertEqual(entry.data["url"], "")
        self.assertEqual(entry.data["api_key"], "test")
        self.assertEqual(entry.data["user_id"], "test")
        self.assertEqual(entry.data["drop_minutes"], 15)
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))
