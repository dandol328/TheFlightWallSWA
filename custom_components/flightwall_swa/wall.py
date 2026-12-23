"""FreeBirdWall Mini local dashboard protocol. No calls to FlightWall cloud."""

import re
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address, IPv4Network

from aiohttp import ClientError, ClientSession, ClientTimeout

from .schedule import Leg

MAX_LEGS = 20
AFTER = timedelta(minutes=30)
BEFORE = timedelta(hours=2)


class WallError(Exception):
    """A safe status to expose through Home Assistant."""


def wall_address(value: str) -> str:
    """Use a reserved LAN address so a pairing key cannot follow a redirect."""
    ip = IPv4Address(value)
    if not any(
        ip in IPv4Network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Use a private IPv4 address")
    return str(ip)


def active_leg(legs: list[Leg], now: datetime) -> Leg | None:
    """Match FreeBirdWall fw_sched_view priority, including short turns."""
    for leg in legs:
        if leg.departure <= now < leg.arrival:
            return leg
    for leg in reversed(legs):
        if leg.arrival <= now < leg.arrival + AFTER:
            return leg
    return next((leg for leg in legs if now < leg.departure <= now + BEFORE), None)


def display_message(leg: Leg) -> str:
    return (
        f"DEP {leg.origin} {leg.departure:%H:%M} {leg.departure_zone} "
        f"ARR {leg.destination} {leg.arrival:%H:%M} {leg.arrival_zone}"
    )


def utc_minute(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def payload(legs: list[Leg], now: datetime) -> dict:
    """Produce the canonical JSON returned by the Mini after saving."""
    selected = [leg for leg in legs if leg.arrival + AFTER > now][:MAX_LEGS]
    active = active_leg(selected, now)
    return {
        "enabled": bool(selected),
        "show_upcoming": True,
        "main_view": "message",
        "upcoming_view": "list",
        "show_deadhead": False,
        "show_reserve": False,
        "message": display_message(active) if active else "",
        "legs": [
            {
                "al": "SWA",
                "fn": leg.number,
                "orig": leg.origin,
                "dest": leg.destination,
                "dep": utc_minute(leg.departure),
                "arr": utc_minute(leg.arrival),
                "type": "operating",
                "canceled": False,
            }
            for leg in selected
        ],
    }


class Mini:
    def __init__(self, session: ClientSession, host: str, key: str | None = None):
        self.session = session
        self.url = f"http://{wall_address(host)}/api"
        self.key = key

    async def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            async with self.session.request(
                method,
                self.url + path,
                json=body,
                headers=headers,
                timeout=ClientTimeout(total=8),
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403, 409):
                    raise WallError("pair_again")
                if response.status != 200:
                    raise WallError("wall_error")
                result = await response.json()
                if not isinstance(result, dict):
                    raise WallError("wall_error")
                return result
        except (ClientError, TimeoutError, ValueError) as exc:
            raise WallError("wall_error") from exc

    async def start(self) -> None:
        if "seconds" not in await self._request("POST", "/pair/start"):
            raise WallError("wall_error")

    async def finish(self, code: str) -> str:
        if not re.fullmatch(r"[0-9]{6}", code):
            raise WallError("pair_again")
        result = await self._request("POST", "/pair/finish", {"code": code})
        key = result.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise WallError("wall_error")
        return key

    async def publish(self, desired: dict, previous: dict | None) -> None:
        """Refuse to replace manual trips or messages. Compare before every write."""
        current = await self._request("GET", "/sync")
        if current == desired:
            return
        if set(current) != set(desired) or not isinstance(current["legs"], list):
            raise WallError("incompatible")
        if (current["legs"] or current["message"]) and current != previous:
            raise WallError("conflict")
        if not desired["legs"] and not current["legs"] and not current["message"]:
            return
        if await self._request("PUT", "/sync", desired) != desired:
            raise WallError("unconfirmed")
