"""Exercise the real HTTP client against an isolated Mini simulator."""

from datetime import datetime, timedelta
from unittest import IsolatedAsyncioTestCase, TestCase

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from custom_components.flightwall_swa.source import demo
from custom_components.flightwall_swa.wall import Mini, WallError, payload, wall_address

NOW = datetime.fromisoformat("2026-12-22T01:05Z")
LEGS = demo(NOW)


class PayloadTests(TestCase):
    def test_short_turns_and_midnight(self):
        cases = (
            ("2026-12-21T22:04Z", ""),
            ("2026-12-21T22:05Z", "DEP MCI 18:05 CST ARR SAT 20:05 CST"),
            ("2026-12-22T02:34Z", "DEP MCI 18:05 CST ARR SAT 20:05 CST"),
            ("2026-12-22T02:35Z", "DEP SAT 20:45 CST ARR HOU 21:45 CST"),
            ("2026-12-22T04:15Z", "DEP HOU 22:30 CST ARR ABQ 23:55 MST"),
            ("2026-12-22T07:25Z", ""),
        )
        for time, expected in cases:
            data = payload(LEGS, datetime.fromisoformat(time))
            self.assertEqual(data["message"], expected)
        self.assertFalse(data["enabled"])
        self.assertEqual(data["legs"], [])

    def test_utc_and_capacity(self):
        legs = [leg for i in range(10) for leg in demo(NOW + timedelta(days=i))]
        result = payload(legs, NOW)["legs"]
        self.assertEqual(len(result), 20)
        self.assertEqual(
            result[2],
            {
                "al": "SWA",
                "fn": "2048",
                "orig": "HOU",
                "dest": "ABQ",
                "dep": "2026-12-22T04:30Z",
                "arr": "2026-12-22T06:55Z",
                "type": "operating",
                "canceled": False,
            },
        )

    def test_private_ipv4_only(self):
        for bad in (
            "169.254.169.254",
            "127.0.0.1",
            "example.com",
            "192.168.1.8:8080",
            "172.32.0.1",
        ):
            with self.assertRaises(ValueError):
                wall_address(bad)


class WallTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.current = payload([], NOW)
        self.writes = []
        self.key = "a" * 64
        self.error = None

        async def handle(request):
            if request.path == "/api/pair/start" and request.method == "POST":
                return web.json_response({"seconds": 120})
            if request.path == "/api/pair/finish" and request.method == "POST":
                if await request.json() == {"code": "001234"}:
                    return web.json_response({"key": self.key})
                return web.json_response({}, status=403)
            if request.path != "/api/sync":
                raise web.HTTPNotFound()
            if request.headers.get("Authorization") != "Bearer " + self.key:
                raise web.HTTPUnauthorized()
            if self.error:
                raise self.error
            if request.method == "PUT":
                self.current = await request.json()
                self.writes.append(self.current)
            return web.json_response(self.current)

        app = web.Application()
        app.router.add_route("*", "/{path:.*}", handle)
        server = await self.enterAsyncContext(TestServer(app))
        session = await self.enterAsyncContext(ClientSession())
        self.wall = Mini(session, "10.0.0.2")
        self.wall.url = str(server.make_url("/api"))
        await self.wall.start()
        self.wall.key = await self.wall.finish("001234")

    async def test_change_then_noop_then_clear(self):
        data = payload(LEGS, NOW)
        await self.wall.publish(data, None)
        await self.wall.publish(data, data)
        await self.wall.publish(payload([], NOW), data)
        self.assertEqual(self.writes, [data, payload([], NOW)])

    async def test_no_overwrite(self):
        self.current["message"] = "Manual message"
        with self.assertRaisesRegex(WallError, "conflict"):
            await self.wall.publish(payload(LEGS, NOW), None)
        self.current = {"enabled": False, "legs": []}
        with self.assertRaisesRegex(WallError, "incompatible"):
            await self.wall.publish(payload(LEGS, NOW), None)
        self.assertEqual(self.writes, [])

    async def test_redirect_and_auth_errors(self):
        self.error = web.HTTPFound("/api/pair/start")
        with self.assertRaisesRegex(WallError, "wall_error"):
            await self.wall.publish(payload(LEGS, NOW), None)
        self.wall.key = None
        with self.assertRaisesRegex(WallError, "pair_again"):
            await self.wall.publish(payload(LEGS, NOW), None)
        self.assertEqual(self.writes, [])
