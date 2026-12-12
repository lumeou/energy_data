"""Config flow for Energy Data."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import probatio
from homeassistant.config_entries import (
    ConfigFlow as ConfigFlowBase,
)
from homeassistant.config_entries import (
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import selector

from .api.provider import (
    EnergyDataProvider,
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
    create_energy_data_provider,
)
from .const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
    LEGACY_OPT_POWER_PRICE_P1_ENTITY,
    LEGACY_OPT_POWER_PRICE_P2_ENTITY,
    OPT_ADDITIONAL_CHARGES,
    OPT_CNMC_AUTOCONSUMPTION,
    OPT_CNMC_ENABLED,
    OPT_CNMC_POSTAL_CODE,
    OPT_CNMC_PV_INSTALLATION_DATE,
    OPT_CNMC_PV_POWER_KW,
    OPT_ELECTRICITY_TAX_ENTITY,
    OPT_ENERGY_PRICE_ENTITY,
    OPT_EXPORT_COMPENSATION_ENTITY,
    OPT_METER_RENT_ENTITY,
    OPT_POWER_CHARGE_ENTITY,
    OPT_SOCIAL_BONUS_ENTITY,
    OPT_TARIFF_PROFILE_NAME,
    OPT_TARIFF_PROFILES,
    OPT_VAT_ENTITY,
)
from .costs.extra_charges import (
    ChargeBasis,
    ConfiguredAdditionalCharge,
    parse_configured_additional_charges,
    serialize_configured_additional_charges,
)
from .costs.tariff_profiles import (
    DEFAULT_TARIFF_PROFILE_NAME,
    ConfiguredTariffProfile,
    parse_configured_tariff_profiles,
    serialize_configured_tariff_profile,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry, OptionsFlow
    from homeassistant.core import State

    from .models import Supply

ENERGY_PRICE_UNITS = frozenset({"€/kWh", "EUR/kWh"})
DAILY_CHARGE_UNITS = frozenset({"€/day", "EUR/day", "€/día", "EUR/día"})
PERCENTAGE_UNITS = frozenset({"%"})

TARIFF_ENTITY_UNITS = {
    OPT_ENERGY_PRICE_ENTITY: ENERGY_PRICE_UNITS,
    OPT_POWER_CHARGE_ENTITY: DAILY_CHARGE_UNITS,
    OPT_METER_RENT_ENTITY: DAILY_CHARGE_UNITS,
    OPT_SOCIAL_BONUS_ENTITY: DAILY_CHARGE_UNITS,
    OPT_ELECTRICITY_TAX_ENTITY: PERCENTAGE_UNITS,
    OPT_VAT_ENTITY: PERCENTAGE_UNITS,
    OPT_EXPORT_COMPENSATION_ENTITY: ENERGY_PRICE_UNITS,
}


def _validate_tariff_sensor_state(
    state: State | None, accepted_units: frozenset[str]
) -> str | None:
    """Validate a selected tariff sensor for hourly long-term statistics."""
    if state is None or state.state in ("unknown", "unavailable"):
        return "invalid_entity"
    if state.attributes.get("unit_of_measurement") not in accepted_units:
        return "invalid_unit"
    if state.attributes.get("state_class") != "measurement":
        return "no_statistics"
    try:
        value = Decimal(state.state)
    except InvalidOperation, ValueError:
        return "invalid_value"
    if not value.is_finite():
        return "invalid_value"
    try:
        numeric_value = float(value)
    except OverflowError:
        return "invalid_value"
    if numeric_value in (float("inf"), float("-inf")):
        return "invalid_value"
    return None


def _validate_energy_price_state(state: State | None) -> str | None:
    """Validate a selected energy-price sensor."""
    return _validate_tariff_sensor_state(state, ENERGY_PRICE_UNITS)


def _validate_cnmc_postal_code(enabled: bool, value: Any) -> str | None:
    """Require a five-digit postal code only when CNMC is enabled."""
    if not enabled:
        return None
    if not isinstance(value, str) or len(value) != 5 or not value.isdigit():
        return "invalid_postal_code"
    return None


def _validate_cnmc_autoconsumption(
    enabled: Any, raw_power: Any, raw_installation_date: Any, today: date
) -> tuple[Decimal, date] | str | None:
    """Validate manually supplied PV settings without silently guessing."""
    if type(enabled) is not bool:
        return "invalid_cnmc_autoconsumption"
    if not enabled:
        return None
    if not isinstance(raw_power, str):
        return "invalid_cnmc_pv_power"
    try:
        power = Decimal(raw_power.strip())
    except (InvalidOperation, ValueError):
        return "invalid_cnmc_pv_power"
    if not power.is_finite() or power <= 0:
        return "invalid_cnmc_pv_power"
    if not isinstance(raw_installation_date, str):
        return "invalid_cnmc_installation_date"
    try:
        installation_date = date.fromisoformat(raw_installation_date.strip())
    except ValueError:
        return "invalid_cnmc_installation_date"
    if installation_date.isoformat() != raw_installation_date.strip():
        return "invalid_cnmc_installation_date"
    if installation_date > today:
        return "invalid_cnmc_installation_date"
    return power, installation_date


def _cups_unique_id(cups: str) -> str:
    """Create a stable config-entry identifier without storing CUPS in the ID."""
    digest = hashlib.sha256(cups.upper().encode()).hexdigest()
    return f"supply_{digest}"


def _credentials_schema(user_input: dict[str, Any] | None = None) -> probatio.Schema:
    """Build the credential form schema."""
    defaults = user_input or {}
    return probatio.Schema(
        {
            probatio.Required(
                CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")
            ): str,
            probatio.Required(CONF_PASSWORD): selector({"text": {"type": "password"}}),
        }
    )


class ConfigFlow(ConfigFlowBase, domain=DOMAIN):
    """Handle account authentication and per-supply setup."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the per-supply tariff options flow."""
        return EnergyDataOptionsFlow()

    def __init__(self) -> None:
        """Initialize temporary flow state."""
        self._user_input: dict[str, Any] = {}
        self._supplies: dict[str, Supply] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Authenticate and retrieve the user's available supplies."""
        errors: dict[str, str] = {}
        if user_input is not None:
            provider = self._provider(
                user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
            )
            try:
                await provider.async_authenticate()
                supplies = await provider.async_get_supplies()
            except EnergyDataProviderAuthenticationError:
                errors["base"] = "invalid_auth"
            except EnergyDataProviderRateLimitError:
                errors["base"] = "cannot_connect"
            except EnergyDataProviderConnectionError:
                errors["base"] = "cannot_connect"
            except EnergyDataProviderInvalidResponseError:
                errors["base"] = "invalid_response"
            except EnergyDataProviderError:
                errors["base"] = "cannot_connect"
            else:
                existing = {
                    entry.data.get(CONF_CUPS, "").upper()
                    for entry in self._async_current_entries(include_ignore=False)
                }
                available = [
                    supply for supply in supplies if supply.cups.upper() not in existing
                ]
                if not available:
                    return self.async_abort(
                        reason="all_configured" if supplies else "no_supplies"
                    )
                self._user_input = dict(user_input)
                self._supplies = {supply.cups: supply for supply in available}
                return await self.async_step_supply()

        return self.async_show_form(
            step_id="user",
            data_schema=_credentials_schema(user_input),
            errors=errors,
        )

    async def async_step_supply(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose one supply for this config entry."""
        if user_input is not None:
            supply = self._supplies.get(user_input[CONF_CUPS])
            if supply is None:
                return self.async_abort(reason="invalid_supply")
            await self.async_set_unique_id(_cups_unique_id(supply.cups))
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Supply ending {supply.cups[-4:]}",
                data={
                    **self._user_input,
                    CONF_CUPS: supply.cups,
                    CONF_DISTRIBUTOR_CODE: supply.distributor_code,
                    CONF_POINT_TYPE: supply.point_type,
                },
            )

        return self.async_show_form(
            step_id="supply",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_CUPS): selector(
                        {
                            "select": {
                                "options": [
                                    {"label": cups, "value": cups}
                                    for cups in self._supplies
                                ],
                                "mode": "dropdown",
                            }
                        }
                    )
                }
            ),
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start reauthentication after Datadis rejects stored credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate and save a replacement password."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            provider = self._provider(
                entry.data[CONF_USERNAME], user_input[CONF_PASSWORD]
            )
            try:
                await provider.async_authenticate()
            except EnergyDataProviderAuthenticationError:
                errors["base"] = "invalid_auth"
            except EnergyDataProviderRateLimitError:
                errors["base"] = "cannot_connect"
            except EnergyDataProviderConnectionError:
                errors["base"] = "cannot_connect"
            except EnergyDataProviderInvalidResponseError:
                errors["base"] = "invalid_response"
            except EnergyDataProviderError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_PASSWORD): selector(
                        {"text": {"type": "password"}}
                    )
                }
            ),
            errors=errors,
        )

    def _provider(self, username: str, password: str) -> EnergyDataProvider:
        """Create a short-lived provider for flow validation."""
        return create_energy_data_provider(
            async_get_clientsession(self.hass),
            username,
            password,
            ZoneInfo(self.hass.config.time_zone),
        )


class EnergyDataOptionsFlow(OptionsFlowWithReload):
    """Configure named tariff profiles and their additional charges."""

    def __init__(self) -> None:
        """Initialize draft options for the multi-step editor."""
        self._options_draft: dict[str, Any] | None = None
        self._selected_charge_id: str | None = None
        self._selected_profile_id = "default"
        self._pending_profile: ConfiguredTariffProfile | None = None

    def _draft(self) -> dict[str, Any]:
        if self._options_draft is None:
            self._options_draft = dict(self.config_entry.options)
        return self._options_draft

    def _profiles(self) -> tuple[ConfiguredTariffProfile, ...]:
        return parse_configured_tariff_profiles(self._draft())[1:]

    def _profile(self, profile_id: str) -> ConfiguredTariffProfile | None:
        if (
            self._pending_profile is not None
            and self._pending_profile.profile_id == profile_id
        ):
            return self._pending_profile
        return next(
            (
                profile
                for profile in self._profiles()
                if profile.profile_id == profile_id
            ),
            None,
        )

    def _charges(self) -> tuple[ConfiguredAdditionalCharge, ...]:
        if self._selected_profile_id == "default":
            return parse_configured_additional_charges(
                self._draft().get(OPT_ADDITIONAL_CHARGES)
            )
        profile = self._profile(self._selected_profile_id)
        if profile is None:
            raise ValueError("Selected tariff profile does not exist")
        return profile.additional_charges

    def _save_profiles(self, profiles: tuple[ConfiguredTariffProfile, ...]) -> None:
        self._draft()[OPT_TARIFF_PROFILES] = [
            serialize_configured_tariff_profile(profile) for profile in profiles
        ]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options navigation menu."""
        self._draft()
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "tariff",
                "additional_charges",
                "tariff_profiles",
                "cnmc",
                "finish",
            ],
        )

    async def async_step_tariff(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate and save fixed tariff inputs to the flow draft."""
        errors: dict[str, str] = {}
        if user_input is not None:
            profile_name = user_input.get(OPT_TARIFF_PROFILE_NAME)
            entity_id = user_input.get(OPT_ENERGY_PRICE_ENTITY)
            error = _validate_energy_price_state(
                self.hass.states.get(entity_id) if isinstance(entity_id, str) else None
            )
            if error is None:
                for tariff_entity, accepted_units in TARIFF_ENTITY_UNITS.items():
                    if tariff_entity == OPT_ENERGY_PRICE_ENTITY:
                        continue
                    selected_entity = user_input.get(tariff_entity)
                    if selected_entity is None or selected_entity == "":
                        continue
                    if not isinstance(selected_entity, str):
                        error = "invalid_entity"
                        break
                    error = _validate_tariff_sensor_state(
                        self.hass.states.get(selected_entity), accepted_units
                    )
                    if error is not None:
                        break
            if error is None and profile_name is not None:
                error = self._validate_profile_name(
                    profile_name, exclude_profile_id="default"
                )
            if error is None:
                options = {
                    **self._draft(),
                    OPT_ENERGY_PRICE_ENTITY: entity_id,
                }
                if profile_name is not None:
                    options[OPT_TARIFF_PROFILE_NAME] = profile_name.strip()
                for tariff_entity in TARIFF_ENTITY_UNITS:
                    if tariff_entity == OPT_ENERGY_PRICE_ENTITY:
                        continue
                    selected_entity = user_input.get(tariff_entity)
                    if isinstance(selected_entity, str) and selected_entity:
                        options[tariff_entity] = selected_entity
                    else:
                        options.pop(tariff_entity, None)
                options.pop(LEGACY_OPT_POWER_PRICE_P1_ENTITY, None)
                options.pop(LEGACY_OPT_POWER_PRICE_P2_ENTITY, None)
                self._options_draft = options
                return await self.async_step_init()
            errors["base"] = error

        return self._show_tariff_form(errors)

    def _show_tariff_form(
        self, errors: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        draft = self._draft()
        schema = self.add_suggested_values_to_schema(
            probatio.Schema(
                {
                    probatio.Optional(
                        OPT_TARIFF_PROFILE_NAME,
                        default=draft.get(
                            OPT_TARIFF_PROFILE_NAME, DEFAULT_TARIFF_PROFILE_NAME
                        ),
                    ): str,
                    probatio.Required(OPT_ENERGY_PRICE_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_POWER_CHARGE_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_METER_RENT_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_SOCIAL_BONUS_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_ELECTRICITY_TAX_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_VAT_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    probatio.Optional(OPT_EXPORT_COMPENSATION_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                }
            ),
            draft,
        )
        return self.async_show_form(
            step_id="tariff",
            data_schema=schema,
            errors=errors or {},
            description_placeholders={
                "legacy_power_notice": (
                    "Old period-based power rates are not used; select a sensor "
                    "with the total daily charge."
                    if draft.get(LEGACY_OPT_POWER_PRICE_P1_ENTITY)
                    or draft.get(LEGACY_OPT_POWER_PRICE_P2_ENTITY)
                    else ""
                )
            },
        )

    async def async_step_cnmc(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure the separate, explicit CNMC simulation opt-in."""
        errors: dict[str, str] = {}
        if user_input is not None:
            enabled = user_input.get(OPT_CNMC_ENABLED)
            if type(enabled) is not bool:
                errors["base"] = "invalid_cnmc_enabled"
            else:
                raw_postal_code = user_input.get(OPT_CNMC_POSTAL_CODE, "")
                postal_code = (
                    raw_postal_code.strip()
                    if isinstance(raw_postal_code, str)
                    else ""
                )
                error = _validate_cnmc_postal_code(enabled, postal_code)
                if error is not None:
                    errors["base"] = error
                else:
                    autoconsumption = _validate_cnmc_autoconsumption(
                        user_input.get(OPT_CNMC_AUTOCONSUMPTION),
                        user_input.get(OPT_CNMC_PV_POWER_KW),
                        user_input.get(OPT_CNMC_PV_INSTALLATION_DATE),
                        datetime.now(
                            ZoneInfo(self.hass.config.time_zone)
                        ).date(),
                    )
                    if isinstance(autoconsumption, str):
                        errors["base"] = autoconsumption
                    else:
                        options = dict(self._draft())
                        options[OPT_CNMC_ENABLED] = enabled
                        options[OPT_CNMC_AUTOCONSUMPTION] = user_input[
                            OPT_CNMC_AUTOCONSUMPTION
                        ]
                        if enabled:
                            options[OPT_CNMC_POSTAL_CODE] = postal_code
                        else:
                            options.pop(OPT_CNMC_POSTAL_CODE, None)
                        if autoconsumption is not None:
                            power, installation_date = autoconsumption
                            options[OPT_CNMC_PV_POWER_KW] = str(power)
                            options[OPT_CNMC_PV_INSTALLATION_DATE] = (
                                installation_date.isoformat()
                            )
                        else:
                            options.pop(OPT_CNMC_PV_POWER_KW, None)
                            options.pop(OPT_CNMC_PV_INSTALLATION_DATE, None)
                        self._options_draft = options
                        return await self.async_step_init()

        return self._show_cnmc_form(errors)

    def _show_cnmc_form(self, errors: dict[str, str] | None = None) -> ConfigFlowResult:
        draft = self._draft()
        schema = self.add_suggested_values_to_schema(
            probatio.Schema(
                {
                    probatio.Required(
                        OPT_CNMC_ENABLED,
                        default=draft.get(OPT_CNMC_ENABLED, False),
                    ): bool,
                    probatio.Optional(OPT_CNMC_POSTAL_CODE): str,
                    probatio.Required(
                        OPT_CNMC_AUTOCONSUMPTION,
                        default=draft.get(OPT_CNMC_AUTOCONSUMPTION, False),
                    ): bool,
                    probatio.Optional(OPT_CNMC_PV_POWER_KW): str,
                    probatio.Optional(OPT_CNMC_PV_INSTALLATION_DATE): str,
                }
            ),
            draft,
        )
        return self.async_show_form(
            step_id="cnmc",
            data_schema=schema,
            errors=errors or {},
        )

    async def async_step_tariff_profiles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show actions for additional named tariff profiles."""
        menu_options = ["add_tariff_profile"]
        if self._profiles():
            menu_options.extend(
                [
                    "edit_tariff_profile",
                    "remove_tariff_profile",
                    "profile_additional_charges",
                ]
            )
        menu_options.append("back_to_settings")
        return self.async_show_menu(
            step_id="tariff_profiles",
            menu_options=menu_options,
        )

    async def async_step_add_tariff_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start a new profile before collecting its sensor inputs."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input.get("name")
            error = self._validate_profile_name(name)
            if error is None:
                assert isinstance(name, str)
                self._pending_profile = ConfiguredTariffProfile(
                    profile_id=uuid4().hex,
                    name=name.strip(),
                    energy_price_entity=None,
                    power_charge_entity=None,
                    meter_rent_entity=None,
                    social_bonus_entity=None,
                    electricity_tax_entity=None,
                    vat_entity=None,
                    export_compensation_entity=None,
                    additional_charges=(),
                )
                self._selected_profile_id = self._pending_profile.profile_id
                return self._show_tariff_profile_form(self._pending_profile)
            errors["base"] = error
        return self.async_show_form(
            step_id="add_tariff_profile",
            data_schema=probatio.Schema({probatio.Required("name"): str}),
            errors=errors,
        )

    async def async_step_edit_tariff_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select an additional profile to edit."""
        profiles = self._profiles()
        if user_input is not None:
            profile_id = user_input.get("profile_id")
            profile = next(
                (item for item in profiles if item.profile_id == profile_id), None
            )
            if profile is None:
                return self.async_show_form(
                    step_id="edit_tariff_profile",
                    data_schema=self._profile_selection_schema(profiles),
                    errors={"base": "invalid_tariff_profile"},
                )
            self._selected_profile_id = profile.profile_id
            return self._show_tariff_profile_form(profile)
        return self.async_show_form(
            step_id="edit_tariff_profile",
            data_schema=self._profile_selection_schema(profiles),
        )

    async def async_step_edit_tariff_profile_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate profile inputs while preserving its stable identifier."""
        profile = self._profile(self._selected_profile_id)
        if profile is None:
            self._pending_profile = None
            self._selected_profile_id = "default"
            return await self.async_step_tariff_profiles()

        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input.get("name")
            error = self._validate_profile_name(
                name, exclude_profile_id=profile.profile_id
            )
            if error is None:
                error = self._validate_profile_sensor_input(user_input)
            if error is None:
                assert isinstance(name, str)
                updated = replace(
                    profile,
                    name=name.strip(),
                    energy_price_entity=user_input[OPT_ENERGY_PRICE_ENTITY],
                    power_charge_entity=user_input.get(OPT_POWER_CHARGE_ENTITY),
                    meter_rent_entity=user_input.get(OPT_METER_RENT_ENTITY),
                    social_bonus_entity=user_input.get(OPT_SOCIAL_BONUS_ENTITY),
                    electricity_tax_entity=user_input.get(OPT_ELECTRICITY_TAX_ENTITY),
                    vat_entity=user_input.get(OPT_VAT_ENTITY),
                    export_compensation_entity=user_input.get(
                        OPT_EXPORT_COMPENSATION_ENTITY
                    ),
                )
                profiles = self._profiles()
                if self._pending_profile is not None:
                    profiles = (*profiles, updated)
                else:
                    profiles = tuple(
                        updated if item.profile_id == profile.profile_id else item
                        for item in profiles
                    )
                self._save_profiles(profiles)
                self._pending_profile = None
                self._selected_profile_id = "default"
                return await self.async_step_tariff_profiles()
            errors["base"] = error
        return self._show_tariff_profile_form(profile, errors=errors)

    async def async_step_remove_tariff_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one non-default profile and its associated options."""
        profiles = self._profiles()
        if user_input is not None:
            profile_id = user_input.get("profile_id")
            if not isinstance(profile_id, str) or not any(
                item.profile_id == profile_id for item in profiles
            ):
                return self.async_show_form(
                    step_id="remove_tariff_profile",
                    data_schema=self._profile_selection_schema(profiles),
                    errors={"base": "invalid_tariff_profile"},
                )
            self._save_profiles(
                tuple(item for item in profiles if item.profile_id != profile_id)
            )
            self._selected_profile_id = "default"
            return await self.async_step_tariff_profiles()
        return self.async_show_form(
            step_id="remove_tariff_profile",
            data_schema=self._profile_selection_schema(profiles),
        )

    async def async_step_profile_additional_charges(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select which additional profile's charges to manage."""
        profiles = self._profiles()
        if user_input is not None:
            profile_id = user_input.get("profile_id")
            if not isinstance(profile_id, str) or not any(
                item.profile_id == profile_id for item in profiles
            ):
                return self.async_show_form(
                    step_id="profile_additional_charges",
                    data_schema=self._profile_selection_schema(profiles),
                    errors={"base": "invalid_tariff_profile"},
                )
            self._selected_profile_id = profile_id
            return await self.async_step_additional_charges()
        return self.async_show_form(
            step_id="profile_additional_charges",
            data_schema=self._profile_selection_schema(profiles),
        )

    def _profile_selection_schema(
        self, profiles: tuple[ConfiguredTariffProfile, ...]
    ) -> probatio.Schema:
        return probatio.Schema(
            {
                probatio.Required("profile_id"): selector(
                    {
                        "select": {
                            "options": [
                                {"label": profile.name, "value": profile.profile_id}
                                for profile in profiles
                            ],
                            "mode": "dropdown",
                        }
                    }
                )
            }
        )

    def _show_tariff_profile_form(
        self,
        profile: ConfiguredTariffProfile,
        *,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        values = {
            "name": profile.name,
            OPT_ENERGY_PRICE_ENTITY: profile.energy_price_entity,
            OPT_POWER_CHARGE_ENTITY: profile.power_charge_entity,
            OPT_METER_RENT_ENTITY: profile.meter_rent_entity,
            OPT_SOCIAL_BONUS_ENTITY: profile.social_bonus_entity,
            OPT_ELECTRICITY_TAX_ENTITY: profile.electricity_tax_entity,
            OPT_VAT_ENTITY: profile.vat_entity,
            OPT_EXPORT_COMPENSATION_ENTITY: profile.export_compensation_entity,
        }
        schema = self.add_suggested_values_to_schema(
            probatio.Schema(
                {
                    probatio.Required("name"): str,
                    probatio.Required(OPT_ENERGY_PRICE_ENTITY): selector(
                        {"entity": {"domain": "sensor"}}
                    ),
                    **{
                        probatio.Optional(option): selector(
                            {"entity": {"domain": "sensor"}}
                        )
                        for option in TARIFF_ENTITY_UNITS
                        if option != OPT_ENERGY_PRICE_ENTITY
                    },
                }
            ),
            values,
        )
        return self.async_show_form(
            step_id="edit_tariff_profile_details",
            data_schema=schema,
            errors=errors or {},
        )

    def _validate_profile_name(
        self, name: Any, *, exclude_profile_id: str | None = None
    ) -> str | None:
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 64:
            return "invalid_tariff_profile_name"
        normalized_name = name.strip().casefold()
        default_name = self._draft().get(
            OPT_TARIFF_PROFILE_NAME, DEFAULT_TARIFF_PROFILE_NAME
        )
        if (
            exclude_profile_id != "default"
            and isinstance(default_name, str)
            and normalized_name == default_name.strip().casefold()
        ):
            return "duplicate_tariff_profile_name"
        if any(
            profile.profile_id != exclude_profile_id
            and normalized_name == profile.name.casefold()
            for profile in self._profiles()
        ):
            return "duplicate_tariff_profile_name"
        return None

    def _validate_profile_sensor_input(self, user_input: dict[str, Any]) -> str | None:
        energy_entity = user_input.get(OPT_ENERGY_PRICE_ENTITY)
        error = _validate_energy_price_state(
            self.hass.states.get(energy_entity)
            if isinstance(energy_entity, str)
            else None
        )
        if error is not None:
            return error
        for option, accepted_units in TARIFF_ENTITY_UNITS.items():
            if option == OPT_ENERGY_PRICE_ENTITY:
                continue
            entity_id = user_input.get(option)
            if entity_id is None or entity_id == "":
                continue
            if not isinstance(entity_id, str):
                return "invalid_entity"
            error = _validate_tariff_sensor_state(
                self.hass.states.get(entity_id), accepted_units
            )
            if error is not None:
                return error
        return None

    async def async_step_additional_charges(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show charge-management actions."""
        menu_options = ["add_extra_charge"]
        if self._charges():
            menu_options.extend(["edit_extra_charge", "remove_extra_charge"])
        menu_options.append("back_to_settings")
        return self.async_show_menu(
            step_id="additional_charges",
            menu_options=menu_options,
        )

    async def async_step_add_extra_charge(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add one additional charge and allow adding any number of entries."""
        errors: dict[str, str] = {}
        if user_input is not None:
            error = self._validate_extra_charge_input(user_input)
            if error is None:
                charges = self._charges()
                charge = ConfiguredAdditionalCharge(
                    charge_id=uuid4().hex,
                    name=user_input["name"].strip(),
                    entity_id=user_input["entity_id"],
                    basis=ChargeBasis(user_input["basis"]),
                    electricity_taxable=user_input["electricity_taxable"],
                )
                self._save_charges((*charges, charge))
                return await self.async_step_additional_charges()
            errors["base"] = error
        return self._show_extra_charge_form("add_extra_charge", errors=errors)

    async def async_step_edit_extra_charge(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select a configured charge to edit."""
        charges = self._charges()
        if user_input is not None:
            charge_id = user_input.get("charge_id")
            charge = next(
                (item for item in charges if item.charge_id == charge_id), None
            )
            if charge is None:
                return self.async_show_form(
                    step_id="edit_extra_charge",
                    data_schema=self._charge_selection_schema(charges),
                    errors={"base": "invalid_extra_charge"},
                )
            self._selected_charge_id = charge.charge_id
            return self._show_extra_charge_form(
                "edit_extra_charge_details", charge=charge
            )
        return self.async_show_form(
            step_id="edit_extra_charge",
            data_schema=self._charge_selection_schema(charges),
        )

    async def async_step_edit_extra_charge_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate edits while preserving the charge's stable identifier."""
        charge = next(
            (
                item
                for item in self._charges()
                if item.charge_id == self._selected_charge_id
            ),
            None,
        )
        if charge is None:
            return await self.async_step_additional_charges()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = self._validate_extra_charge_input(
                user_input, exclude_charge_id=charge.charge_id
            )
            if error is None:
                updated = replace(
                    charge,
                    name=user_input["name"].strip(),
                    entity_id=user_input["entity_id"],
                    basis=ChargeBasis(user_input["basis"]),
                    electricity_taxable=user_input["electricity_taxable"],
                )
                self._save_charges(
                    tuple(
                        updated if item.charge_id == charge.charge_id else item
                        for item in self._charges()
                    )
                )
                self._selected_charge_id = None
                return await self.async_step_additional_charges()
            errors["base"] = error
        return self._show_extra_charge_form(
            "edit_extra_charge_details", charge=charge, errors=errors
        )

    async def async_step_remove_extra_charge(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one configured charge."""
        charges = self._charges()
        if user_input is not None:
            charge_id = user_input.get("charge_id")
            if not any(item.charge_id == charge_id for item in charges):
                return self.async_show_form(
                    step_id="remove_extra_charge",
                    data_schema=self._charge_selection_schema(charges),
                    errors={"base": "invalid_extra_charge"},
                )
            self._save_charges(
                tuple(item for item in charges if item.charge_id != charge_id)
            )
            return await self.async_step_additional_charges()
        return self.async_show_form(
            step_id="remove_extra_charge",
            data_schema=self._charge_selection_schema(charges),
        )

    async def async_step_back_to_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Return to the options menu without saving the draft."""
        if self._selected_profile_id != "default":
            self._selected_profile_id = "default"
            return await self.async_step_tariff_profiles()
        return await self.async_step_init()

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save all configured tariff options."""
        draft = self._draft()
        if not draft.get(OPT_ENERGY_PRICE_ENTITY):
            return self._show_tariff_form({"base": "energy_price_required"})
        return self.async_create_entry(title="", data=draft)

    def _charge_selection_schema(
        self, charges: tuple[ConfiguredAdditionalCharge, ...]
    ) -> probatio.Schema:
        return probatio.Schema(
            {
                probatio.Required("charge_id"): selector(
                    {
                        "select": {
                            "options": [
                                {
                                    "label": charge.name,
                                    "value": charge.charge_id,
                                }
                                for charge in charges
                            ],
                            "mode": "dropdown",
                        }
                    }
                )
            }
        )

    def _show_extra_charge_form(
        self,
        step_id: str,
        *,
        charge: ConfiguredAdditionalCharge | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "name",
                        default=charge.name if charge else "",
                    ): str,
                    probatio.Required(
                        "entity_id",
                        default=charge.entity_id if charge else None,
                    ): selector({"entity": {"domain": "sensor"}}),
                    probatio.Required(
                        "basis",
                        default=charge.basis.value if charge else "per_kwh",
                    ): selector(
                        {
                            "select": {
                                "options": [
                                    {"label": "EUR/kWh", "value": "per_kwh"},
                                    {"label": "EUR/day", "value": "per_day"},
                                ],
                                "mode": "dropdown",
                            }
                        }
                    ),
                    probatio.Required(
                        "electricity_taxable",
                        default=charge.electricity_taxable if charge else True,
                    ): bool,
                }
            ),
            errors=errors or {},
        )

    def _validate_extra_charge_input(
        self,
        user_input: dict[str, Any],
        *,
        exclude_charge_id: str | None = None,
    ) -> str | None:
        name = user_input.get("name")
        entity_id = user_input.get("entity_id")
        basis_value = user_input.get("basis")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 64:
            return "invalid_extra_charge_name"
        if any(
            charge.charge_id != exclude_charge_id
            and charge.name.casefold() == name.strip().casefold()
            for charge in self._charges()
        ):
            return "duplicate_extra_charge_name"
        if not isinstance(entity_id, str):
            return "invalid_entity"
        if not isinstance(basis_value, str):
            return "invalid_extra_charge_basis"
        try:
            basis = ChargeBasis(basis_value)
        except ValueError:
            return "invalid_extra_charge_basis"
        if type(user_input.get("electricity_taxable")) is not bool:
            return "invalid_extra_charge_taxability"
        accepted_units = (
            ENERGY_PRICE_UNITS if basis is ChargeBasis.PER_KWH else DAILY_CHARGE_UNITS
        )
        return _validate_tariff_sensor_state(
            self.hass.states.get(entity_id), accepted_units
        )

    def _save_charges(self, charges: tuple[ConfiguredAdditionalCharge, ...]) -> None:
        if self._selected_profile_id == "default":
            self._draft()[OPT_ADDITIONAL_CHARGES] = (
                serialize_configured_additional_charges(charges) if charges else []
            )
            return

        profile = self._profile(self._selected_profile_id)
        if profile is None:
            raise ValueError("Selected tariff profile does not exist")
        self._save_profiles(
            tuple(
                replace(item, additional_charges=charges)
                if item.profile_id == profile.profile_id
                else item
                for item in self._profiles()
            )
        )
