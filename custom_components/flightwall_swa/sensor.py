"""Preview leg details independently of the wall's network state."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [ScheduleSensor(entry.runtime_data), StatusSensor(entry.runtime_data)]
    )


class ScheduleSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "SWA schedule"
    _attr_icon = "mdi:airplane-clock"
    _unrecorded_attributes = frozenset({"legs"})

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.config_entry.entry_id + "_schedule"

    @property
    def available(self):
        return super().available and self.coordinator.data.status != "calendar_error"

    @property
    def native_value(self):
        legs = self.coordinator.data.legs
        return f"SWA{legs[0].number}" if legs else "no_flights"

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {
            "source": "icloud"
            if self.coordinator.config_entry.data.get("url")
            else "demo",
            "legs": [
                {
                    "flight": f"SWA{leg.number}",
                    "origin": leg.origin,
                    "departure": leg.departure.isoformat(),
                    "departure_zone": leg.departure_zone,
                    "destination": leg.destination,
                    "arrival": leg.arrival.isoformat(),
                    "arrival_zone": leg.arrival_zone,
                }
                for leg in data.legs
            ],
        }


class StatusSensor(CoordinatorEntity, SensorEntity):
    _attr_name = "SWA wall status"
    _attr_icon = "mdi:monitor-dashboard"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.config_entry.entry_id + "_status"

    @property
    def native_value(self):
        return self.coordinator.data.status

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        settings = self.coordinator.config_entry.data
        return {
            "tracked": None if data.tracked is None else [
                {"flight": code, "managed": managed} for code, managed in data.tracked
            ],
            "active_calendar": list(data.calendar),
            "capacity": 5,
            "sync_calendar": self.coordinator.sync_calendar,
            "drop_minutes": settings.get("drop_minutes", 30),
            "calendar_saved": bool(settings.get("url")),
            "api_key_saved": bool(settings.get("api_key")),
            "user_id_saved": bool(settings.get("user_id")),
            "credentials_saved": bool(settings.get("api_key") and settings.get("user_id")),
            "interval": settings.get("interval", 2),
            "recheck": settings.get("recheck", 600),
        }
