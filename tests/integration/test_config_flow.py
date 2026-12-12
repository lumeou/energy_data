"""Home Assistant config-flow tests with mocked provider access."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH

from custom_components.energy_data import config_flow as config_flow_module
from custom_components.energy_data.api.provider import (
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
)
from custom_components.energy_data.config_flow import ConfigFlow, EnergyDataOptionsFlow
from custom_components.energy_data.const import (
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
    OPT_TARIFF_PROFILES,
    OPT_VAT_ENTITY,
)
from custom_components.energy_data.models import Supply

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

CUPS = "ES0000000000000000AA"
SUPPLY = Supply(CUPS, "1234", 1)
EXTRA_CHARGE = {
    "id": "test-charge",
    "name": "Community fee",
    "entity_id": "sensor.community_fee",
    "basis": "per_kwh",
    "electricity_taxable": True,
}


class MockProvider:
    """Mock provider authentication and supply discovery without HTTP."""

    def __init__(self, _session, _username, password, _timezone):
        self.password = password

    async def async_authenticate(self):
        errors = {
            "bad-auth": EnergyDataProviderAuthenticationError,
            "offline": EnergyDataProviderConnectionError,
            "rate-limited": EnergyDataProviderRateLimitError,
            "invalid-response": EnergyDataProviderInvalidResponseError,
            "provider-error": EnergyDataProviderError,
        }
        error = errors.get(self.password)
        if error is not None:
            raise error()

    async def async_get_supplies(self):
        if self.password == "no-supplies":
            return []
        return [SUPPLY]


async def _start_user_flow(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def _create_entry(hass: HomeAssistant):
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: "valid-test-password"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CUPS: CUPS}
    )
    assert result["type"] == "create_entry"
    assert result["title"] == "Supply ending 00AA"
    assert result["result"].unique_id == (
        f"supply_{hashlib.sha256(CUPS.upper().encode()).hexdigest()}"
    )
    return result


@pytest.fixture
def mocked_provider():
    """Replace network and entry setup with deterministic local behavior."""
    with (
        patch(
            "custom_components.energy_data.config_flow.create_energy_data_provider",
            MockProvider,
        ),
        patch(
            "custom_components.energy_data.config_flow.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.async_setup_entry",
            new=AsyncMock(return_value=None),
        ),
    ):
        yield


@pytest.mark.parametrize(
    ("password", "expected_error"),
    [
        ("bad-auth", "invalid_auth"),
        ("offline", "cannot_connect"),
        ("rate-limited", "cannot_connect"),
        ("invalid-response", "invalid_response"),
        ("provider-error", "cannot_connect"),
    ],
)
async def test_user_flow_recovers_from_provider_errors(
    hass: HomeAssistant, mocked_provider, password: str, expected_error: str
) -> None:
    """Authentication and connection failures can be retried in the same flow."""
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: password},
    )

    assert result["type"] == "form"
    assert result["errors"] == {"base": expected_error}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: "valid-test-password"},
    )
    assert result["step_id"] == "supply"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CUPS: CUPS}
    )
    assert result["type"] == "create_entry"
    assert result["data"] == {
        CONF_USERNAME: "test-user",
        CONF_PASSWORD: "valid-test-password",
        CONF_CUPS: CUPS,
        CONF_DISTRIBUTOR_CODE: "1234",
        CONF_POINT_TYPE: 1,
    }


@pytest.mark.parametrize(
    ("password", "expected_error"),
    [
        ("bad-auth", "invalid_auth"),
        ("offline", "cannot_connect"),
        ("rate-limited", "cannot_connect"),
        ("invalid-response", "invalid_response"),
        ("provider-error", "cannot_connect"),
    ],
)
async def test_reauth_flow_recovers_after_provider_errors(
    hass: HomeAssistant,
    mocked_provider,
    password: str,
    expected_error: str,
) -> None:
    """Reauth preserves entry data until replacement credentials authenticate."""
    created = await _create_entry(hass)
    assert created["type"] == "create_entry"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    original_data = dict(entry.data)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: password}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": expected_error}
    assert entry.data == original_data

    replacement_password = "replacement-password"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: replacement_password}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**original_data, CONF_PASSWORD: replacement_password}


async def test_user_flow_rejects_already_configured_supply(
    hass: HomeAssistant, mocked_provider
) -> None:
    """A second setup for the same CUPS aborts before supply selection."""
    created = await _create_entry(hass)
    assert created["type"] == "create_entry"

    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: "valid-test-password"},
    )

    assert result["type"] == "abort"
    assert result["reason"] == "all_configured"


async def test_user_flow_aborts_when_provider_returns_no_supplies(
    hass: HomeAssistant, mocked_provider
) -> None:
    """An authenticated account without supplies cannot create an entry."""
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: "no-supplies"},
    )

    assert result["type"] == "abort"
    assert result["reason"] == "no_supplies"


async def test_supply_step_aborts_when_selection_is_not_in_flow_state() -> None:
    """The handler rejects a forged or stale supply selection."""
    flow = ConfigFlow()
    abort_result = {"type": "abort", "reason": "invalid_supply"}
    with patch.object(flow, "async_abort", return_value=abort_result) as abort:
        result = await flow.async_step_supply({CONF_CUPS: CUPS})

    assert result == abort_result
    abort.assert_called_once_with(reason="invalid_supply")


async def test_user_flow_catches_duplicate_added_after_supply_discovery(
    hass: HomeAssistant, mocked_provider
) -> None:
    """The unique-ID guard handles a duplicate created during supply selection."""
    result = await _start_user_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "test-user", CONF_PASSWORD: "valid-test-password"},
    )
    flow_id = result["flow_id"]
    assert result["step_id"] == "supply"

    await _create_entry(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, {CONF_CUPS: CUPS})

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


async def test_options_flow_requires_postal_code_for_explicit_cnmc_opt_in(
    hass: HomeAssistant, mocked_provider
) -> None:
    """CNMC has its own opt-in flow and validates postal code before saving."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set(
        "sensor.test_hourly_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.test_hourly_price",
        },
    )
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "cnmc"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "12A",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2024-01-27",
        },
    )
    assert result["step_id"] == "cnmc"
    assert result["errors"] == {"base": "invalid_postal_code"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "-5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2024-01-27",
        },
    )
    assert result["step_id"] == "cnmc"
    assert result["errors"] == {"base": "invalid_cnmc_pv_power"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "27/01/2024",
        },
    )
    assert result["step_id"] == "cnmc"
    assert result["errors"] == {"base": "invalid_cnmc_installation_date"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2024-01-27",
        },
    )
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"
    assert entry.options[OPT_CNMC_ENABLED] is True
    assert entry.options[OPT_CNMC_POSTAL_CODE] == "28013"
    assert entry.options[OPT_CNMC_AUTOCONSUMPTION] is True
    assert entry.options[OPT_CNMC_PV_POWER_KW] == "5.2"
    assert entry.options[OPT_CNMC_PV_INSTALLATION_DATE] == "2024-01-27"


@pytest.mark.parametrize(
    ("sensor_state", "attributes", "expected_error"),
    [
        (None, {}, "invalid_entity"),
        ("unknown", {"unit_of_measurement": "€/kWh"}, "invalid_entity"),
        ("unavailable", {"unit_of_measurement": "€/kWh"}, "invalid_entity"),
        (
            "0.12",
            {"unit_of_measurement": "W", "state_class": "measurement"},
            "invalid_unit",
        ),
        ("0.12", {"unit_of_measurement": "€/kWh"}, "no_statistics"),
        (
            "not-a-number",
            {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
            "invalid_value",
        ),
        (
            "NaN",
            {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
            "invalid_value",
        ),
        (
            "1e10000",
            {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
            "invalid_value",
        ),
    ],
)
async def test_options_flow_rejects_invalid_energy_price_and_recovers(
    hass: HomeAssistant,
    mocked_provider,
    sensor_state: str | None,
    attributes: dict[str, str],
    expected_error: str,
) -> None:
    """Every tariff sensor validation error can be corrected in the same flow."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    if sensor_state is not None:
        hass.states.async_set("sensor.energy_price", sensor_state, attributes)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    tariff_input = {
        OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], tariff_input
    )
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": expected_error}

    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], tariff_input
    )
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"


async def test_options_flow_rejects_invalid_optional_sensor_and_recovers(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Invalid optional tariff sensors do not discard the draft."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.power_charge",
        "0.45",
        {"unit_of_measurement": "W", "state_class": "measurement"},
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    tariff_input = {
        OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
        OPT_POWER_CHARGE_ENTITY: "sensor.power_charge",
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], tariff_input
    )
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "invalid_unit"}

    hass.states.async_set(
        "sensor.power_charge",
        "0.45",
        {"unit_of_measurement": "€/day", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], tariff_input
    )
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"


async def test_options_flow_recovers_from_numeric_conversion_overflow(
    hass: HomeAssistant, mocked_provider
) -> None:
    """A conversion overflow is reported as an invalid tariff sensor value."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    tariff_input = {
        OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
    }

    with patch.object(
        config_flow_module, "float", side_effect=OverflowError, create=True
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], tariff_input
        )
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "invalid_value"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], tariff_input
    )
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"


async def test_options_flow_requires_energy_price_before_finish_and_recovers(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Finishing without a price sensor returns to the tariff form."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "energy_price_required"}

    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"


async def test_options_flow_saves_tariff_inputs_with_aggregate_power_charge(
    hass: HomeAssistant, mocked_provider
) -> None:
    """All selected tariff inputs are validated and saved as entry options."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    sensor_units = {
        OPT_ENERGY_PRICE_ENTITY: "€/kWh",
        OPT_POWER_CHARGE_ENTITY: "€/day",
        OPT_METER_RENT_ENTITY: "€/day",
        OPT_SOCIAL_BONUS_ENTITY: "€/day",
        OPT_ELECTRICITY_TAX_ENTITY: "%",
        OPT_VAT_ENTITY: "%",
        OPT_EXPORT_COMPENSATION_ENTITY: "EUR/kWh",
    }
    for option, unit in sensor_units.items():
        hass.states.async_set(
            f"sensor.{option}",
            "0.1",
            {"unit_of_measurement": unit, "state_class": "measurement"},
        )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: f"sensor.{OPT_ENERGY_PRICE_ENTITY}",
            OPT_POWER_CHARGE_ENTITY: f"sensor.{OPT_POWER_CHARGE_ENTITY}",
            OPT_METER_RENT_ENTITY: f"sensor.{OPT_METER_RENT_ENTITY}",
            OPT_SOCIAL_BONUS_ENTITY: f"sensor.{OPT_SOCIAL_BONUS_ENTITY}",
            OPT_ELECTRICITY_TAX_ENTITY: f"sensor.{OPT_ELECTRICITY_TAX_ENTITY}",
            OPT_VAT_ENTITY: f"sensor.{OPT_VAT_ENTITY}",
            OPT_EXPORT_COMPENSATION_ENTITY: f"sensor.{OPT_EXPORT_COMPENSATION_ENTITY}",
        },
    )

    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"
    assert entry.options[OPT_POWER_CHARGE_ENTITY] == (
        f"sensor.{OPT_POWER_CHARGE_ENTITY}"
    )
    assert entry.options[OPT_METER_RENT_ENTITY] == (f"sensor.{OPT_METER_RENT_ENTITY}")
    assert entry.options[OPT_SOCIAL_BONUS_ENTITY] == (
        f"sensor.{OPT_SOCIAL_BONUS_ENTITY}"
    )
    assert entry.options[OPT_ELECTRICITY_TAX_ENTITY] == (
        f"sensor.{OPT_ELECTRICITY_TAX_ENTITY}"
    )
    assert entry.options[OPT_VAT_ENTITY] == f"sensor.{OPT_VAT_ENTITY}"
    assert entry.options[OPT_EXPORT_COMPENSATION_ENTITY] == (
        f"sensor.{OPT_EXPORT_COMPENSATION_ENTITY}"
    )


async def test_options_flow_removes_legacy_period_power_options(
    hass: HomeAssistant, mocked_provider
) -> None:
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(
        entry,
        options={
            LEGACY_OPT_POWER_PRICE_P1_ENTITY: "sensor.old_power_p1",
            LEGACY_OPT_POWER_PRICE_P2_ENTITY: "sensor.old_power_p2",
        },
    )
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.total_power",
        "0.45",
        {"unit_of_measurement": "€/day", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
            OPT_POWER_CHARGE_ENTITY: "sensor.total_power",
        },
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"
    assert entry.options[OPT_POWER_CHARGE_ENTITY] == "sensor.total_power"
    assert LEGACY_OPT_POWER_PRICE_P1_ENTITY not in entry.options
    assert LEGACY_OPT_POWER_PRICE_P2_ENTITY not in entry.options


async def test_options_flow_adds_edits_and_removes_additional_charges(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Additional charges are repeatable and retain stable IDs when edited."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.community_fee",
        "0.001",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.daily_fee",
        "0.02",
        {"unit_of_measurement": "€/day", "state_class": "measurement"},
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "additional_charges"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Wrong basis",
            "entity_id": "sensor.daily_fee",
            "basis": "per_kwh",
            "electricity_taxable": True,
        },
    )
    assert result["step_id"] == "add_extra_charge"
    assert result["errors"] == {"base": "invalid_unit"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Community fee",
            "entity_id": "sensor.community_fee",
            "basis": "per_kwh",
            "electricity_taxable": True,
        },
    )
    assert result["step_id"] == "additional_charges"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Daily fee",
            "entity_id": "sensor.daily_fee",
            "basis": "per_day",
            "electricity_taxable": False,
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )

    assert result["type"] == "create_entry"
    saved_charges = entry.options[OPT_ADDITIONAL_CHARGES]
    assert [charge["name"] for charge in saved_charges] == [
        "Community fee",
        "Daily fee",
    ]
    assert saved_charges[0]["basis"] == "per_kwh"
    assert saved_charges[0]["electricity_taxable"] is True
    assert saved_charges[1]["basis"] == "per_day"
    assert saved_charges[1]["electricity_taxable"] is False

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "additional_charges"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"charge_id": saved_charges[0]["id"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Daily fee",
            "entity_id": "sensor.community_fee",
            "basis": "per_kwh",
            "electricity_taxable": False,
        },
    )
    assert result["step_id"] == "edit_extra_charge_details"
    assert result["errors"] == {"base": "duplicate_extra_charge_name"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Community minimum",
            "entity_id": "sensor.community_fee",
            "basis": "per_kwh",
            "electricity_taxable": False,
        },
    )
    assert result["step_id"] == "additional_charges"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"charge_id": saved_charges[1]["id"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )

    assert result["type"] == "create_entry"
    assert entry.options[OPT_ADDITIONAL_CHARGES] == [
        {
            **saved_charges[0],
            "name": "Community minimum",
            "electricity_taxable": False,
        }
    ]


async def test_additional_charge_name_errors_recover_without_losing_draft(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Blank, overlong, and duplicate charge names remain correctable."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.community_fee",
        "0.001",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    hass.states.async_set(
        "sensor.daily_fee",
        "0.02",
        {"unit_of_measurement": "€/day", "state_class": "measurement"},
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "additional_charges"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_extra_charge"}
    )
    charge_input = {
        "name": "",
        "entity_id": "sensor.community_fee",
        "basis": "per_kwh",
        "electricity_taxable": True,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], charge_input
    )
    assert result["step_id"] == "add_extra_charge"
    assert result["errors"] == {"base": "invalid_extra_charge_name"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**charge_input, "name": "x" * 65}
    )
    assert result["step_id"] == "add_extra_charge"
    assert result["errors"] == {"base": "invalid_extra_charge_name"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**charge_input, "name": "Community fee"}
    )
    assert result["step_id"] == "additional_charges"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**charge_input, "name": " community FEE "}
    )
    assert result["step_id"] == "add_extra_charge"
    assert result["errors"] == {"base": "duplicate_extra_charge_name"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Daily fee",
            "entity_id": "sensor.daily_fee",
            "basis": "per_day",
            "electricity_taxable": False,
        },
    )
    assert result["step_id"] == "additional_charges"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )

    assert result["type"] == "create_entry"
    assert [charge["name"] for charge in entry.options[OPT_ADDITIONAL_CHARGES]] == [
        "Community fee",
        "Daily fee",
    ]


@pytest.mark.parametrize(
    ("charge_input", "expected_error"),
    [
        (
            {
                "name": "Valid name",
                "entity_id": None,
                "basis": "per_kwh",
                "electricity_taxable": True,
            },
            "invalid_entity",
        ),
        (
            {
                "name": "Valid name",
                "entity_id": "sensor.community_fee",
                "basis": None,
                "electricity_taxable": True,
            },
            "invalid_extra_charge_basis",
        ),
        (
            {
                "name": "Valid name",
                "entity_id": "sensor.community_fee",
                "basis": "unknown",
                "electricity_taxable": True,
            },
            "invalid_extra_charge_basis",
        ),
        (
            {
                "name": "Valid name",
                "entity_id": "sensor.community_fee",
                "basis": "per_kwh",
                "electricity_taxable": 1,
            },
            "invalid_extra_charge_taxability",
        ),
    ],
)
async def test_extra_charge_validator_rejects_malformed_values(
    charge_input: dict[str, object], expected_error: str
) -> None:
    """Malformed inputs rejected by form selectors remain guarded in the flow."""
    flow = EnergyDataOptionsFlow()
    flow._options_draft = {OPT_ADDITIONAL_CHARGES: []}

    assert flow._validate_extra_charge_input(charge_input) == expected_error


async def test_extra_charge_edit_and_remove_reject_unknown_ids() -> None:
    """Charge selection handlers show an error for stale identifiers."""
    flow = EnergyDataOptionsFlow()
    flow._options_draft = {OPT_ADDITIONAL_CHARGES: [EXTRA_CHARGE]}
    form_result = {"type": "form"}

    with patch.object(flow, "async_show_form", return_value=form_result) as show_form:
        result = await flow.async_step_edit_extra_charge({"charge_id": "unknown"})
    assert result == form_result
    assert show_form.call_args.kwargs["errors"] == {"base": "invalid_extra_charge"}

    with patch.object(flow, "async_show_form", return_value=form_result) as show_form:
        result = await flow.async_step_remove_extra_charge({"charge_id": "unknown"})
    assert result == form_result
    assert show_form.call_args.kwargs["errors"] == {"base": "invalid_extra_charge"}


async def test_tariff_step_rejects_non_string_optional_entity_id(
    hass: HomeAssistant,
) -> None:
    """Malformed non-UI input cannot bypass tariff entity validation."""
    hass.states.async_set(
        "sensor.energy_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    flow = EnergyDataOptionsFlow()
    flow.hass = hass
    flow._options_draft = {}
    form_result = {"type": "form", "errors": {"base": "invalid_entity"}}
    with patch.object(flow, "_show_tariff_form", return_value=form_result):
        result = await flow.async_step_tariff(
            {
                OPT_ENERGY_PRICE_ENTITY: "sensor.energy_price",
                OPT_POWER_CHARGE_ENTITY: 123,
            }
        )

    assert result == form_result


async def test_edit_step_returns_to_charge_menu_on_stale_selection() -> None:
    """A stale edit selection returns to the current charge menu."""
    flow = EnergyDataOptionsFlow()
    flow._options_draft = {OPT_ADDITIONAL_CHARGES: []}
    flow._selected_charge_id = "removed-charge"
    menu_result = {"type": "menu"}
    show_menu = AsyncMock(return_value=menu_result)
    with patch.object(flow, "async_step_additional_charges", show_menu):
        result = await flow.async_step_edit_extra_charge_details()

    assert result == menu_result
    show_menu.assert_awaited_once_with()


async def test_edit_details_shows_form_before_submission() -> None:
    """The selected charge editor presents its initial form."""
    flow = EnergyDataOptionsFlow()
    flow._options_draft = {OPT_ADDITIONAL_CHARGES: [EXTRA_CHARGE]}
    flow._selected_charge_id = "test-charge"
    form_result = {"type": "form"}
    with patch.object(flow, "_show_extra_charge_form", return_value=form_result):
        result = await flow.async_step_edit_extra_charge_details()

    assert result == form_result


async def test_options_flow_adds_edits_and_removes_named_tariff_profiles(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Named profiles have validated sensors and retain their IDs when edited."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    for entity_id in ("sensor.default_price", "sensor.updated_market_price"):
        hass.states.async_set(
            entity_id,
            "0.12",
            {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
        )
    hass.states.async_set(
        "sensor.market_price",
        "0.12",
        {"unit_of_measurement": "W", "state_class": "measurement"},
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.default_price",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff_profiles"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_tariff_profile"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Market offer"}
    )
    assert result["step_id"] == "edit_tariff_profile_details"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Market offer",
            OPT_ENERGY_PRICE_ENTITY: "sensor.market_price",
        },
    )
    assert result["step_id"] == "edit_tariff_profile_details"
    assert result["errors"] == {"base": "invalid_unit"}
    hass.states.async_set(
        "sensor.market_price",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Market offer",
            OPT_ENERGY_PRICE_ENTITY: "sensor.market_price",
        },
    )
    assert result["step_id"] == "tariff_profiles"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == "create_entry"

    profile = entry.options[OPT_TARIFF_PROFILES][0]
    profile_id = profile["id"]
    assert profile["name"] == "Market offer"
    assert profile[OPT_ENERGY_PRICE_ENTITY] == "sensor.market_price"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff_profiles"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_tariff_profile"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"profile_id": profile_id}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Updated market offer",
            OPT_ENERGY_PRICE_ENTITY: "sensor.updated_market_price",
        },
    )
    assert result["step_id"] == "tariff_profiles"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_tariff_profile"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"profile_id": profile_id}
    )
    assert result["step_id"] == "tariff_profiles"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )

    assert result["type"] == "create_entry"
    assert entry.options[OPT_TARIFF_PROFILES] == []


async def test_options_flow_keeps_profile_additional_charges_separate(
    hass: HomeAssistant, mocked_provider
) -> None:
    """Managing a profile's charges does not change the default profile."""
    await _create_entry(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.config_entries.async_update_entry(
        entry,
        options={
            OPT_ENERGY_PRICE_ENTITY: "sensor.default_price",
            OPT_TARIFF_PROFILES: [
                {
                    "id": "market-offer",
                    "name": "Market offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.market_price",
                }
            ],
        },
    )
    for entity_id, unit in (
        ("sensor.default_price", "€/kWh"),
        ("sensor.market_price", "€/kWh"),
        ("sensor.service_fee", "€/day"),
    ):
        hass.states.async_set(
            entity_id,
            "0.12",
            {"unit_of_measurement": unit, "state_class": "measurement"},
        )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "tariff_profiles"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "profile_additional_charges"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"profile_id": "market-offer"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_extra_charge"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Service fee",
            "entity_id": "sensor.service_fee",
            "basis": "per_day",
            "electricity_taxable": False,
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "back_to_settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )

    assert result["type"] == "create_entry"
    assert entry.options.get(OPT_ADDITIONAL_CHARGES, []) == []
    assert (
        entry.options[OPT_TARIFF_PROFILES][0][OPT_ADDITIONAL_CHARGES][0]["name"]
        == "Service fee"
    )
