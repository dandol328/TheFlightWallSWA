"""Paired FlightWall cloud configuration client. Never send the calendar URL."""

import asyncio
import re
from datetime import UTC, datetime
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from aiohttp import ClientError, ClientTimeout


URL = "https://api.theflightwall.com/v3/configuration"
LIMIT = 5


class WallError(Exception):
    """Cloud status safe to expose in Home Assistant."""


def normalize(value):
    code = value.strip().upper().replace(" ", "")
    if not code:
        return ""
    match = re.fullmatch(r"(?:SWA|WN)?(\d{1,4})", code)
    if match:
        return f"SWA{int(match[1])}"
    if not re.fullmatch(r"[A-Z0-9]{2,3}[0-9]{1,4}[A-Z]?", code):
        raise ValueError("Enter a flight number or callsign")
    return code


def manual_list(value):
    codes = [normalize(item) for item in (value or "").split(",")]
    unique = list(dict.fromkeys(code for code in codes if code))
    if len(unique) > LIMIT:
        raise ValueError("Keep up to five manual flights")
    return unique


def edit_manual(current, value):
    """Accept both complete lists and atomic panel edits."""
    value = value.strip()
    if value.startswith(("+", "-")):
        code = normalize(value[1:])
        if not code:
            raise ValueError("Enter a flight number")
        codes = manual_list(current)
        if value.startswith("+"):
            codes.append(code)
        else:
            codes = [item for item in codes if item != code]
        value = ",".join(codes)
    return ",".join(manual_list(value))


def active(legs, now, manual):
    codes = manual_list(manual)
    for leg in sorted(legs, key=lambda leg: leg.departure):
        if leg.departure <= now < leg.arrival:
            codes.append(normalize(leg.number))
    return list(dict.fromkeys(codes))


class Cloud:
    def __init__(self, session, data, owner):
        self.session = session
        self.owner = owner
        self.headers = {"x-api-key": data["api_key"], "x-user-id": data["user_id"]}
        self.interval = data["interval"]
        self.next_request = self.retry = 0
        self.lock = asyncio.Lock()
        self.tracked = None

    def identity(self, code):
        return str(uuid5(NAMESPACE_URL, f"flightwall_swa/{self.owner}/{code}"))

    async def request(self, method="GET", **kwargs):
        async with self.lock:
            if monotonic() < self.retry:
                raise WallError("rate_limited")
            await asyncio.sleep(max(0, self.next_request - monotonic()))
            self.next_request = monotonic() + self.interval
            headers = {**self.headers, **kwargs.pop("headers", {})}
            try:
                async with self.session.request(
                    method, URL, headers=headers, allow_redirects=False,
                    timeout=ClientTimeout(total=10), **kwargs
                ) as response:
                    if response.status == 429:
                        wait = response.headers.get("Retry-After", "")
                        self.retry = monotonic() + max(60, int(wait) if wait.isdigit() else 300)
                        raise WallError("rate_limited")
                    if response.status in (409, 412):
                        raise WallError("conflict")
                    if response.status in (401, 403):
                        raise WallError("cloud_auth")
                    if response.status != 200:
                        raise WallError("cloud_error")
                    result = await response.json()
            except (ClientError, TimeoutError, ValueError):
                raise WallError("cloud_error") from None
            try:
                rev = result["revision"]
                items = result["desired"]["request_config"]["tracked_flights"]
                if items is None:
                    items = []
                if not isinstance(rev, str) or not re.fullmatch("[a-zA-Z0-9-]+", rev):
                    raise ValueError
                if not isinstance(items, list) or any(
                    not isinstance(row["id"], str) or not isinstance(row["flight_number"], str)
                    for row in items
                ):
                    raise ValueError
                return rev, items
            except (TypeError, KeyError, ValueError):
                raise WallError("cloud_schema") from None

    async def sync(self, codes):
        rev, rows = await self.request()
        self.tracked = self.describe(rows)
        owned = {}
        keep = []
        for row in rows:
            code = row["flight_number"]
            if row["id"] == self.identity(code):
                owned[code] = row
            else:
                keep.append(row)
        if len(keep) > LIMIT:
            raise WallError("capacity")
        present = {row["flight_number"].upper() for row in keep}
        status = "synced"
        for code in codes:
            if code in present:
                continue
            if len(keep) == LIMIT:
                status = "capacity"
                break
            present.add(code)
            keep.append(owned.get(code) or {
                "flight_number": code, "id": self.identity(code),
                "created_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "post_landing_seconds": 1800,
            })
        if sorted(rows, key=lambda r: r["id"]) != sorted(keep, key=lambda r: r["id"]):
            _, saved = await self.request(
                "PATCH", headers={"If-Match": f'"{rev}"'},
                json={"operations": [{"op": "set", "path": ["request_config", "tracked_flights"],
                                      "value": keep}]},
            )
            if {(r["id"], r["flight_number"]) for r in saved} != {
                (r["id"], r["flight_number"]) for r in keep
            }:
                raise WallError("save_unconfirmed")
            self.tracked = self.describe(saved)
        return status

    def describe(self, rows):
        return tuple(
            (row["flight_number"].upper(), row["id"] == self.identity(row["flight_number"]))
            for row in rows
        )
