"""Set up a Nor282 by address or local discovery."""

from ipaddress import IPv4Address

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST

from .const import DOMAIN, MONITOR, PROFILE, PROFILES
from .coordinator import ERRORS, MonitorError, async_discover, async_probe, read_status


class Nor282ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Identify instruments by serial number, including after a DHCP change."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        """Accept an address or offer the discovered instruments."""
        errors = {}
        if user_input is not None:
            try:
                self._profile = user_input.get(PROFILE, MONITOR)
                host = user_input.get(CONF_HOST, "").strip()
                if host:
                    return await self._connect(host)
                devices = await async_discover(self.hass)
                self._choices = {item["IPAddress"]: str(item["SerialNumber"]) for item in devices}
                if self._choices:
                    return await self.async_step_select()
                errors["base"] = "no_devices"
            except MonitorError as err:
                errors["base"] = str(err)
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Optional(CONF_HOST): str,
                    probatio.Optional(PROFILE, default=MONITOR): probatio.In(PROFILES),
                }
            ),
            errors=errors,
        )

    async def async_step_select(self, user_input=None) -> ConfigFlowResult:
        """Connect only to the selected instrument."""
        errors = {}
        if user_input is not None:
            try:
                host = user_input[CONF_HOST]
                return await self._connect(host, expected_serial=self._choices[host])
            except MonitorError as err:
                errors["base"] = str(err)
        labels = {ip: f"Nor282 {serial} ({ip})" for ip, serial in self._choices.items()}
        return self.async_show_form(
            step_id="select",
            data_schema=probatio.Schema({probatio.Required(CONF_HOST): probatio.In(labels)}),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        """Move an entry to a different IP without changing the device identity."""
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            try:
                self._profile = user_input.get(PROFILE, entry.data.get(PROFILE, MONITOR))
                return await self._connect(user_input[CONF_HOST].strip(), entry)
            except MonitorError as err:
                errors["base"] = str(err)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                    probatio.Optional(
                        PROFILE, default=entry.data.get(PROFILE, MONITOR)
                    ): probatio.In(PROFILES),
                }
            ),
            errors=errors,
        )

    async def _connect(self, host, entry=None, *, expected_serial=None) -> ConfigFlowResult:
        """Validate the mode and identity before saving the address."""
        try:
            address = IPv4Address(host)
        except ValueError as err:
            raise MonitorError("invalid_host") from err
        if address.is_unspecified or address.is_multicast or address.is_reserved:
            raise MonitorError("invalid_host")
        try:
            device = await async_probe(
                self.hass,
                host,
                entry.unique_id if entry else expected_serial,
                self._profile,
                rediscover=entry is not None and host == entry.data[CONF_HOST],
            )
            status = await self.hass.async_add_executor_job(read_status, device, self._profile)
        except ERRORS as err:
            raise MonitorError("cannot_connect") from err
        await self.async_set_unique_id(status.serial)
        host = device["IPAddress"]
        if entry is not None:
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_HOST: host, PROFILE: self._profile}
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Nor282 {status.serial}", data={CONF_HOST: host, PROFILE: self._profile}
        )
