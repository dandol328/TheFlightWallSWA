"""Exercise the actual HA config flow, coordinator, entities and switch offline."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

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

        for module in ("config_flow", "coordinator"):
            self.enterContext(
                patch(
                    f"custom_components.flightwall_swa.{module}.async_get_clientsession"
                )
            )

    async def test_setup(self):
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
        self.assertIsNone(states.get("calendar.swa_flights"))
        self.assertFalse(entry.data["sync_calendar"])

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

    async def test_saved_indicators(self):
        """Saved-state hints must never contain or replace credentials."""
        flow = self.hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        fields = ("url", "api_key", "user_id")
        for name in fields:
            self.assertNotIn("suffix", step["data_schema"].schema[name].config)
        values = {
            "url": "https://p12-caldav.icloud.com/published/2/private-feed-token",
            "api_key": "fake-secret-key",
            "user_id": "fake-secret-id",
        }
        self.enterContext(
            patch(
                "custom_components.flightwall_swa.cloud.Cloud.request",
                return_value=("r", []),
            )
        )
        self.enterContext(
            patch(
                "custom_components.flightwall_swa.coordinator.download",
                return_value=b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n",
            )
        )
        result = await flow.async_configure(step["flow_id"], {**values, "cloud": True})
        self.assertEqual(result["type"], "create_entry")
        entry = result["result"]
        await self.hass.async_block_till_done()
        attrs = self.hass.states.get("sensor.swa_wall_status").attributes
        for name in ("calendar_saved", "api_key_saved", "user_id_saved"):
            self.assertIs(attrs[name], True)

        step = await flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        schema = step["data_schema"].schema
        for name in fields:
            self.assertEqual(schema[name].config["suffix"], "Saved")
            self.assertEqual(schema[name].config["type"], "password")
            self.assertNotIn(values[name].split("/")[-1], str(attrs))
            self.assertNotIn(values[name].split("/")[-1], str(schema))
        self.assertFalse(set(fields) & set(step["data_schema"]({})))
        result = await flow.async_configure(step["flow_id"], {"interval": 4})
        self.assertEqual(result["reason"], "reconfigure_successful")
        await self.hass.async_block_till_done()
        for name in fields:
            self.assertEqual(entry.data[name], values[name])
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))

    async def test_sidebar_settings(self):
        flow = self.hass.config_entries.flow
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(step["flow_id"], {})
        await self.hass.async_block_till_done()
        entry = result["result"]
        coordinator = entry.runtime_data
        msg = {
            "interval": 4,
            "recheck": 180,
            "drop_minutes": 15,
            "api_key": "test",
            "user_id": "test",
            "url": "webcal://p12-caldav.icloud.com/published/2/example",
            "disconnect": False,
        }
        with (
            patch(
                "custom_components.flightwall_swa.cloud.Cloud.request",
                return_value=("r", []),
            ),
            patch(
                "custom_components.flightwall_swa.coordinator.read_calendar",
                return_value=([], b""),
            ),
        ):
            self.assertTrue(await coordinator.update_settings(msg))
        self.assertTrue(entry.data["url"].startswith("https://"))
        with patch("custom_components.flightwall_swa.coordinator.read_calendar", return_value=([], b"")):
            await self.hass.config_entries.async_reload(entry.entry_id)
            await self.hass.async_block_till_done()
        coordinator = entry.runtime_data
        with patch("custom_components.flightwall_swa.coordinator.read_calendar", return_value=([], b"")):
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
        attrs = self.hass.states.get("sensor.swa_wall_status").attributes
        self.assertIs(attrs["calendar_saved"], False)
        self.assertIs(attrs["api_key_saved"], True)
        self.assertIs(attrs["user_id_saved"], True)
        self.assertEqual(entry.data["api_key"], "test")
        self.assertEqual(entry.data["user_id"], "test")
        self.assertEqual(entry.data["drop_minutes"], 15)
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))

    async def test_flight_calendar(self):
        """Opt in, query real HA events, refresh, disconnect, and opt back out."""
        hass = self.hass
        # Register HA's actual calendar services without binding a web server.
        hass.config.components.add("http")
        hass.http = MagicMock()
        entity_id = "calendar.swa_flights"
        flow = hass.config_entries.flow
        now = datetime.fromisoformat("2026-12-22T05:00Z")
        raw = (
            b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//iCal//EN\r\n"
            b"BEGIN:VEVENT\r\nUID:pilot\r\nDTSTART;VALUE=DATE:20261221\r\n"
            b"RRULE:FREQ=DAILY;COUNT=30\r\n"
            b"DESCRIPTION:802 MCI 18:05 CST SAT 20:05 CST\\n"
            b"3779 SAT 20:45 CST HOU 21:45 CST\\n"
            b"2048 HOU 22:30 CST ABQ 23:55 MST\r\nEND:VEVENT\r\n"
            b"BEGIN:VEVENT\r\nUID:later\r\nDTSTART;VALUE=DATE:20270401\r\n"
            b"SUMMARY:2048 HOU 22:30 CDT ABQ 23:55 MDT\r\nEND:VEVENT\r\n"
            b"END:VCALENDAR\r\n"
        )

        async def events(start="2026-12-22T00:00Z", end="2027-04-03T00:00Z"):
            result = await hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": entity_id,
                    "start_date_time": start,
                    "end_date_time": end,
                },
                blocking=True,
                return_response=True,
            )
            return result[entity_id]["events"]

        self.enterContext(patch("homeassistant.util.dt.now", return_value=now))
        download = self.enterContext(
            patch(
                "custom_components.flightwall_swa.coordinator.download",
                return_value=raw,
            )
        )
        step = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(
            step["flow_id"],
            {
                "sync_calendar": True,
                "url": "webcal://p12-caldav.icloud.com/published/2/example",
            },
        )
        await hass.async_block_till_done()
        entry = result["result"]
        state = hass.states.get(entity_id)
        self.assertIsNotNone(state)
        self.assertEqual(state.state, "on")
        self.assertEqual(state.attributes["message"], "SWA2048 · HOU → ABQ")
        self.assertIsNone(hass.states.get("switch.swa_broadcast"))
        reads = download.await_count
        flights = await events()
        self.assertEqual(len(flights), 91)
        self.assertEqual(flights[-1]["summary"], "SWA2048 · HOU → ABQ")
        self.assertIn("23:55 MST", flights[2]["description"])
        self.assertEqual(
            datetime.fromisoformat(flights[2]["end"]),
            datetime.fromisoformat("2026-12-22T06:55Z"),
        )
        self.assertEqual(
            await events("2026-12-22T05:01Z", "2026-12-22T05:02Z"), flights[2:3]
        )
        self.assertEqual(await events("2026-12-22T02:05Z", "2026-12-22T02:45Z"), [])
        self.assertEqual(download.await_count, reads)

        coordinator = entry.runtime_data
        download.side_effect = ValueError("simulated outage")
        coordinator._next_poll = 0
        await coordinator.async_refresh()
        self.assertEqual(hass.states.get(entity_id).state, "unavailable")
        download.side_effect = None
        download.return_value = (
            raw.replace(b"COUNT=30", b"COUNT=1")
            .replace(b"UID:later", b"UID:later\r\nSTATUS:CANCELLED")
            .replace(b"23:55 MST", b"23:59 MST")
        )
        coordinator._next_poll = 0
        await coordinator.async_refresh()
        changed = await events()
        self.assertEqual(len(changed), 3)
        self.assertIn("23:59 MST", changed[-1]["description"])

        settings = {
            "interval": 2,
            "recheck": 600,
            "url": "",
            "api_key": "",
            "user_id": "",
            "disconnect": True,
        }
        self.assertFalse(await coordinator.update_settings(settings))
        self.assertTrue(entry.data["sync_calendar"])
        self.assertEqual(await events(), [])
        self.assertEqual(hass.states.get(entity_id).state, "off")
        self.assertTrue(
            await coordinator.update_settings(
                dict(settings, disconnect=False, sync_calendar=False)
            )
        )
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        self.assertIsNone(hass.states.get(entity_id))
        self.assertTrue(
            await entry.runtime_data.update_settings(
                dict(settings, disconnect=False, sync_calendar=True)
            )
        )
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        self.assertTrue(
            hass.states.get("sensor.swa_wall_status").attributes["sync_calendar"]
        )
        self.assertEqual(await events(), [])
        self.assertTrue(await hass.config_entries.async_unload(entry.entry_id))
