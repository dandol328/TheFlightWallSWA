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
from .source import demo, download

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
