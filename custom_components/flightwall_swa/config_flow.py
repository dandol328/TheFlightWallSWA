"""Set up a preview, or pair to a Mini running FreeBirdWall."""

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .coordinator import read_calendar
from .source import feed_url
from .wall import Mini, WallError, wall_address

SECRET = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self):
        self.old = None
        self.data = {}

    async def async_step_reconfigure(self, user_input=None):
        self.old = self._get_reconfigure_entry()
        if self.old.data.get("broadcast"):
            return self.async_abort(reason="turn_off")
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        existing = self.old.data if self.old else {}
        errors = {}
        if user_input is not None:
            url = user_input.get("url", "").strip()
            host = user_input.get("host", "").strip()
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
            if host:
                try:
                    host = wall_address(host)
                except ValueError:
                    errors["host"] = "address"
            if not errors:
                self.data = {"url": url, "host": host, "broadcast": False}
                if not host:
                    return self._finish()
                if host == existing.get("host") and not user_input.get("pair_again"):
                    self.data.update(key=existing["key"], last=existing.get("last"))
                    return self._finish()
                self.mini = Mini(async_get_clientsession(self.hass), host)
                try:
                    await self.mini.start()
                except WallError as exc:
                    errors["base"] = str(exc)
                else:
                    return await self.async_step_pair()
        fields = {vol.Optional("url"): SECRET, vol.Optional("host"): str}
        if self.old:
            fields[vol.Optional("demo", default=False)] = bool
            fields[vol.Optional("pair_again", default=False)] = bool
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(fields), {"host": existing.get("host", "")}
            ),
            errors=errors,
        )

    async def async_step_pair(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self.data["key"] = await self.mini.finish(user_input["code"].strip())
            except WallError as exc:
                errors["base"] = str(exc)
            else:
                return self._finish()
        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({vol.Required("code"): SECRET}),
            errors=errors,
        )

    def _finish(self):
        if self.old:
            return self.async_update_reload_and_abort(self.old, data=self.data)
        return self.async_create_entry(title="Flight Wall SWA", data=self.data)
