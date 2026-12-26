"""Keep display time independent of the iCloud poll cadence."""

import asyncio
import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from time import monotonic

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .cloud import Cloud, WallError, calendar_window, edit_manual, manual_list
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
    # Changes outside the 20-leg preview must also notify HA calendar listeners.
    calendar_source: bytes | None = field(default=None, repr=False)


async def read_calendar(hass, url, now) -> tuple[list[Leg], bytes]:
    """Keep URL and event details out of errors and avoid blocking the event loop."""
    try:
        raw = await download(async_get_clientsession(hass), url)
        legs = await hass.async_add_executor_job(parse_calendar, raw, now)
        return legs, raw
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
        self.sync_calendar = data.get("sync_calendar", False)
        self._calendar_source = None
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
            updates["drop_minutes"] = msg.get("drop_minutes", self.config_entry.data.get("drop_minutes", 30))
            key, user = msg["api_key"].strip(), msg["user_id"].strip()
            link = msg["url"].strip()
            updates["sync_calendar"] = msg.get("sync_calendar", self.sync_calendar)
            reload_needed = updates["sync_calendar"] != self.sync_calendar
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
                reload_needed |= self.cloud is None
            if link:
                try:
                    updates["url"] = feed_url(link)
                    legs, raw = await read_calendar(self.hass, updates["url"], dt_util.now())
                except ValueError:
                    raise WallError("calendar") from None
            elif msg["disconnect"]:
                updates["url"] = ""
            self._save(**updates)
            if key or user:
                self.cloud = client
            if self.cloud:
                self.cloud.interval = updates["interval"]
                self.cloud.drop_minutes = updates["drop_minutes"]
            if link:
                self._cache = legs
                self._calendar_source = raw if self.sync_calendar else None
                self._next_poll = monotonic() + (60 if self.cloud else 600)
            if msg["disconnect"]:
                self._calendar_source = None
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
                        replace(self.data, status="clear_failed", tracked=self.cloud.tracked)
                    )
                    raise HomeAssistantError(
                        f"Broadcast stopped. Check the Mini for saved trips ({exc})."
                    ) from None
            self._save(broadcast=enabled, confirmed={})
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
                    self._cache, raw = await read_calendar(self.hass, url, now)
                    self._calendar_source = raw if self.sync_calendar else None
                except ValueError:
                    # Do not publish stale or empty data. Keep the switch usable
                    # even if HA restarted during an iCloud outage.
                    return Snapshot([], "calendar_error", self.cloud.tracked if self.cloud else None)
                self._next_poll = monotonic() + (60 if self.cloud else 600)
            return await self._sync(now)

    async def _sync(self, now: datetime) -> Snapshot:
        status = "paused" if self.cloud else "preview"
        data = self.config_entry.data
        minutes = data.get("drop_minutes", 30)
        window = (calendar_window(self._cache, now, minutes, data.get("confirmed"))
                  if data.get("url") else {})
        finished = {k: v for k, v in data.get("finished", {}).items() if window.get(k) == v}
        calendar = [code for code in window if code not in finished]
        manual = manual_list(data.get("manual"))
        if self.cloud and self.broadcasting:
            codes = list(dict.fromkeys(manual + calendar))
            if codes != self._last_codes or monotonic() >= self._next_check:
                # A successful cloud read can reveal an automatic landing removal.
                # Do not resurrect it on a poll or after HA restarts.
                self.cloud.confirmed = {
                    k for k, v in data.get("confirmed", {}).items()
                    if k in manual or (k in window and window[k] == v)
                }
                try:
                    self._cloud_status = await self.cloud.sync(codes)
                except WallError as exc:
                    self._last_codes = None
                    self._cloud_status = str(exc)
                else:
                    if self.cloud.tracked is not None:
                        for code in self.cloud.dropped:
                            if code in manual:
                                manual.remove(code)
                            if code in calendar:
                                finished[code] = window[code]
                                calendar.remove(code)
                        confirmed = {
                            code: window.get(code, "") for code, owned in self.cloud.tracked
                            if owned
                        }
                        changes = dict(confirmed=confirmed, finished=finished, manual=",".join(manual))
                        if any(data.get(k) != v for k, v in changes.items()):
                            self._save(**changes)
                    self._last_codes = list(dict.fromkeys(manual + calendar))
                    self._next_check = monotonic() + data.get("recheck", 600)
            status = self._cloud_status
        return Snapshot(
            [leg for leg in self._cache if leg.arrival > now][:20],
            status,
            self.cloud.tracked if self.cloud else None,
            tuple(calendar),
            ",".join(manual),
            self._calendar_source,
        )
