"""Keep display time independent of the iCloud poll cadence."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .cloud import Cloud, WallError, active, edit_manual
from .feed import parse_calendar
from .schedule import Leg
from .source import demo, download, feed_url

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Snapshot:
    legs: list[Leg]
    status: str
    tracked: tuple[tuple[str, bool], ...] | None = None
    calendar: tuple[str, ...] = ()
    manual: str = ""


async def read_calendar(hass, url, now):
    """Keep URL and event details out of errors and avoid blocking the event loop."""
    try:
        raw = await download(async_get_clientsession(hass), url)
        return await hass.async_add_executor_job(parse_calendar, raw, now)
    except ValueError:
        raise ValueError("Could not read the iCloud calendar") from None


class ScheduleCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(minutes=1),
            always_update=False,
        )
        data = entry.data
        self.cloud = (
            Cloud(async_get_clientsession(hass), data, entry.entry_id)
            if data.get("cloud")
            else None
        )
        self._cache = []
        self._last_codes = None
        self._cloud_status = "paused"
        self._next_poll = self._next_check = 0
        self._lock = asyncio.Lock()

    @property
    def broadcasting(self):
        return self.config_entry.data.get("broadcast", False)

    def _save(self, **updates):
        entry = self.config_entry
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, **updates}
        )

    async def update_settings(self, msg):
        """Validate replacements before updating the entry. Serialize with sync."""
        async with self._lock:
            updates = {"interval": msg["interval"], "recheck": msg["recheck"]}
            key, user = msg["api_key"].strip(), msg["user_id"].strip()
            link = msg["url"].strip()
            reload_needed = False
            if link and msg["disconnect"]:
                raise WallError("calendar_choice")
            if key or user:
                if self.broadcasting:
                    raise WallError("pause_first")
                key = key or self.config_entry.data.get("api_key")
                user = user or self.config_entry.data.get("user_id")
                if not key or not user or not all(
                    v.isascii() and v.isprintable() for v in (key, user)
                ):
                    raise WallError("credentials")
                updates.update(cloud=True, api_key=key, user_id=user)
                client = Cloud(async_get_clientsession(self.hass), updates, self.config_entry.entry_id)
                await client.request()
                reload_needed = self.cloud is None
            if link:
                try:
                    updates["url"] = feed_url(link)
                    legs = await read_calendar(self.hass, updates["url"], dt_util.now())
                except ValueError:
                    raise WallError("calendar") from None
            elif msg["disconnect"]:
                updates["url"] = ""
            self._save(**updates)
            if key or user:
                self.cloud = client
            if self.cloud:
                self.cloud.interval = updates["interval"]
            if link:
                self._cache = legs
                self._next_poll = monotonic() + (60 if self.cloud else 600)
            if msg["disconnect"]:
                self._next_poll = 0
            self._next_check = 0
        if not reload_needed:
            await self.async_refresh()
            self.async_update_listeners()
        return reload_needed

    async def set_manual(self, code):
        async with self._lock:
            self._save(manual=edit_manual(self.config_entry.data.get("manual"), code))
        await self.async_refresh()

    async def set_broadcast(self, enabled):
        async with self._lock:
            if not enabled:
                try:
                    await self.cloud.sync([])
                except WallError as exc:
                    # Always allow the owner to stop future writes.
                    self._save(broadcast=False)
                    self.async_set_updated_data(
                        Snapshot(self.data.legs, "clear_failed", self.cloud.tracked)
                    )
                    raise HomeAssistantError(
                        f"Broadcast stopped. Check the Mini for saved trips ({exc})."
                    ) from None
            self._save(broadcast=enabled)
            self._next_poll = self._next_check = 0
        await self.async_refresh()

    async def _async_update_data(self):
        async with self._lock:
            now = dt_util.now()
            url = self.config_entry.data.get("url")
            if not url:
                self._cache = demo(now)
            elif monotonic() >= self._next_poll:
                try:
                    self._cache = await read_calendar(self.hass, url, now)
                except ValueError:
                    # Do not publish stale or empty data. Keep the switch usable
                    # even if HA restarted during an iCloud outage.
                    return Snapshot([], "calendar_error", self.cloud.tracked if self.cloud else None)
                self._next_poll = monotonic() + (60 if self.cloud else 600)
            return await self._sync(now)

    async def _sync(self, now: datetime) -> Snapshot:
        status = "paused" if self.cloud else "preview"
        data = self.config_entry.data
        calendar = active(self._cache, now, "") if data.get("url") else []
        if self.cloud and self.broadcasting:
            codes = active(self._cache if data.get("url") else [], now, data.get("manual"))
            if codes != self._last_codes or monotonic() >= self._next_check:
                try:
                    self._cloud_status = await self.cloud.sync(codes)
                except WallError as exc:
                    self._last_codes = None
                    self._cloud_status = str(exc)
                else:
                    self._last_codes = codes
                    self._next_check = monotonic() + data.get("recheck", 600)
            status = self._cloud_status
        return Snapshot(
            [leg for leg in self._cache if leg.arrival > now][:20],
            status,
            self.cloud.tracked if self.cloud else None,
            tuple(calendar),
            data.get("manual", ""),
        )
