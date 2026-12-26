"""Configure a preview or the FlightWall cloud API."""

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .cloud import DROP_MINUTES, Cloud, WallError
from .coordinator import read_calendar
from .source import feed_url


def _secret_field(saved: bool) -> selector.TextSelector:
    """Show a status suffix without filling in a secret or a dummy value."""
    config = selector.TextSelectorConfig(
        type=selector.TextSelectorType.PASSWORD, autocomplete="new-password"
    )
    if saved:
        config["suffix"] = "Saved"
    return selector.TextSelector(config)


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self.old = None
        self.data = {}

    async def async_step_reconfigure(self, user_input=None):
        self.old = self._get_reconfigure_entry()
        if self.old.data.get("cloud") and self.old.data.get("broadcast"):
            return self.async_abort(reason="turn_off")
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        existing = self.old.data if self.old else {}
        sync_calendar = (user_input or {}).get("sync_calendar", existing.get("sync_calendar", False))
        errors = {}
        if user_input is not None:
            url = user_input.get("url", "").strip()
            if not url and not user_input.get("demo"):
                url = existing.get("url", "")
            if url and user_input.get("demo"):
                errors["url"] = "choose_one"
            elif url:
                try:
                    url = feed_url(url)
                    await read_calendar(self.hass, url, dt_util.now())
                except ValueError:
                    errors["url"] = "calendar"
            common = dict(existing, url=url, broadcast=False,
                          sync_calendar=sync_calendar,
                          interval=user_input.get("interval", existing.get("interval", 2)),
                          recheck=user_input.get("recheck", existing.get("recheck", 600)),
                          drop_minutes=int(user_input.get("drop_minutes", existing.get("drop_minutes", 30))))
            if user_input.get("cloud"):
                key = user_input.get("api_key", "").strip() or existing.get("api_key")
                user = user_input.get("user_id", "").strip() or existing.get("user_id")
                if not key or not user:
                    errors["base"] = "credentials"
                if not errors:
                    self.data = dict(common, cloud=True, api_key=key, user_id=user)
                    try:
                        await Cloud(async_get_clientsession(self.hass), self.data, "setup").request()
                    except WallError as exc:
                        errors["base"] = str(exc)
                    else:
                        return self._finish()
            elif not errors:
                self.data = dict(common, cloud=False)
                return self._finish()
        fields = {
            vol.Optional("url"): _secret_field(bool(existing.get("url"))),
            vol.Optional("sync_calendar", default=sync_calendar): bool,
            vol.Optional("cloud", default=existing.get("cloud", False)): bool,
            vol.Optional("api_key"): _secret_field(bool(existing.get("api_key"))),
            vol.Optional("user_id"): _secret_field(bool(existing.get("user_id"))),
            vol.Required("drop_minutes", default=str(existing.get("drop_minutes", 30))): vol.In(
                {str(n): f"{n} minutes" for n in DROP_MINUTES}
            ),
            vol.Required("interval", default=existing.get("interval", 2)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=30)
            ),
            vol.Required("recheck", default=existing.get("recheck", 600)): vol.All(
                vol.Coerce(int), vol.Range(min=60, max=3600)
            ),
        }
        if self.old:
            fields[vol.Optional("demo", default=False)] = bool
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(fields),
            errors=errors,
        )

    def _finish(self):
        if self.old:
            return self.async_update_reload_and_abort(self.old, data=self.data)
        return self.async_create_entry(title="Flight Wall SWA", data=self.data)
