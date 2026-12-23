"""Offline tests for the factory Mini."""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.flightwall_swa.cloud import Cloud, WallError, active, edit_manual, normalize


class Tracking(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Cloud(MagicMock(), dict(api_key="fake", user_id="fake", interval=3), "entry")

    def test_active(self):
        now = datetime.fromisoformat("2026-12-23T12:00Z")
        hour = timedelta(hours=1)
        legs = [SimpleNamespace(departure=now+i*hour, arrival=now+(i+1)*hour,
                                number=str(100+i)) for i in (-1, 0, 1)]
        self.assertEqual(active(legs, now, "SWA200"), ["SWA200", "SWA100"])
        self.assertEqual(active(legs, now, "SWA100"), ["SWA100"])
        self.assertEqual(normalize(" wn 854 "), "SWA854")
        self.assertEqual(normalize("1792"), "SWA1792")
        self.assertEqual(normalize(""), "")
        with self.assertRaises(ValueError):
            normalize("bad/url")

    def test_list_edits(self):
        manual = edit_manual("SWA854", "+WN1792")
        self.assertEqual(manual, "SWA854,SWA1792")
        self.assertEqual(edit_manual(manual, "+854"), manual)
        self.assertEqual(edit_manual(manual, "-WN854"), "SWA1792")
        self.assertEqual(edit_manual(manual, ""), "")
        with self.assertRaises(ValueError):
            edit_manual("1,2,3,4,5", "+6")

    async def test_combined_calendar_and_manual(self):
        now = datetime.fromisoformat("2026-12-23T12:00Z")
        leg = SimpleNamespace(departure=now, arrival=now+timedelta(hours=1), number="802")
        rows = [{"id": "app", "flight_number": "UAL123"}]

        async def backend(method="GET", **kwargs):
            if method == "PATCH":
                rows[:] = kwargs["json"]["operations"][0]["value"]
            return "r", rows.copy()

        self.client.request = AsyncMock(side_effect=backend)
        await self.client.sync(active([leg], now, "854,1792,802"))
        self.assertEqual(self.client.tracked, (
            ("UAL123", False), ("SWA854", True), ("SWA1792", True), ("SWA802", True)
        ))
        await self.client.sync(active([leg], now, "1792"))
        self.assertEqual(self.client.tracked, (
            ("UAL123", False), ("SWA1792", True), ("SWA802", True)
        ))

    async def test_preserve_cap_and_cleanup(self):
        c = self.client
        external = [dict(id=str(i), flight_number=f"SWA{i}") for i in range(1, 5)]
        rows = external.copy()

        async def backend(method="GET", **kw):
            if method == "PATCH":
                self.assertEqual(kw["headers"], {"If-Match": '"rev"'})
                op, = kw["json"]["operations"]
                self.assertEqual(op["path"], ["request_config", "tracked_flights"])
                self.assertEqual(op["op"], "set")
                self.assertLessEqual(len(op["value"]), 5)
                rows[:] = op["value"]
            return "rev", rows.copy()

        c.request = AsyncMock(side_effect=backend)
        self.assertEqual(await c.sync(["SWA1", "SWA854", "SWA2", "SWA3", "SWA88"]), "capacity")
        self.assertEqual(rows[-1]["flight_number"], "SWA854")
        self.assertEqual(rows[:4], external)
        c.request.reset_mock()
        self.assertEqual(await c.sync(["SWA854"]), "synced")
        c.request.assert_awaited_once_with()
        await c.sync(["SWA9"])
        self.assertEqual(rows[-1]["flight_number"], "SWA9")
        await c.sync([])
        self.assertEqual(rows, external)

    async def test_backoff_and_spacing(self):
        c = self.client
        response = c.session.request.return_value.__aenter__.return_value
        response.status = 200
        response.json.return_value = {"revision": "r", "desired": {
            "request_config": {"tracked_flights": None}}}
        with patch.object(response, "json", AsyncMock(return_value=response.json.return_value)), patch(
            "custom_components.flightwall_swa.cloud.monotonic", return_value=10
        ), patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertEqual(await c.request(), ("r", []))
            response.status = 429
            response.headers = {"Retry-After": "180"}
            with self.assertRaisesRegex(WallError, "rate_limited"):
                await c.request()
            sleep.assert_awaited_with(3)
            self.assertEqual(c.retry, 190)
            with self.assertRaisesRegex(WallError, "rate_limited"):
                await c.request()
            self.assertEqual(c.session.request.call_count, 2)

    async def test_conflict(self):
        c = self.client
        c.session.request.return_value.__aenter__.return_value.status = 412
        with self.assertRaisesRegex(WallError, "conflict"):
            await c.request()
