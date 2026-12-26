"""Read-only Home Assistant calendar for dated iCloud duty legs."""

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .feed import parse_range
from .schedule import Leg


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([FlightCalendar(entry.runtime_data)])


def _event(leg: Leg) -> CalendarEvent:
    flight = f"SWA{leg.number}"
    return CalendarEvent(
        summary=f"{flight} · {leg.origin} → {leg.destination}",
        start=dt_util.as_local(leg.departure),
        end=dt_util.as_local(leg.arrival),
        location=f"{leg.origin} → {leg.destination}",
        description=(
            f"Depart {leg.origin} {leg.departure:%H:%M} {leg.departure_zone}\n"
            f"Arrive {leg.destination} {leg.arrival:%H:%M} {leg.arrival_zone}"
        ),
        uid=f"{flight}-{leg.origin}-{leg.destination}-{int(leg.departure.timestamp())}",
    )


class FlightCalendar(CoordinatorEntity, CalendarEntity):
    _attr_name = "SWA Flights"
    _attr_icon = "mdi:airplane"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_flights"

    @property
    def available(self):
        return super().available and self.coordinator.data.status != "calendar_error"

    @property
    def event(self) -> CalendarEvent | None:
        data = self.coordinator.data
        if data.calendar_source is None:
            return None
        now = dt_util.now()
        return next((_event(leg) for leg in data.legs if leg.arrival > now), None)

    async def async_get_events(
        self, hass, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Query the same download as the wall, without its tracking or preview limits."""
        raw = self.coordinator.data.calendar_source
        if raw is None or end_date <= start_date:
            return []

        def events():
            legs = parse_range(
                raw, dt_util.as_local(start_date), dt_util.as_local(end_date)
            )
            return [_event(leg) for leg in legs]

        return await hass.async_add_executor_job(events)
