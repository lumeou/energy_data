"""Tests for selected energy-price sensors."""

from homeassistant.core import State

from custom_components.energy_data.config_flow import (
    _validate_cnmc_postal_code,
    _validate_energy_price_state,
    _validate_tariff_sensor_state,
)


def test_price_sensor_requires_numeric_measurement_with_energy_price_unit() -> None:
    state = State(
        "sensor.hourly_price",
        "0.124",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )

    assert _validate_energy_price_state(state) is None


def test_price_sensor_rejects_unavailable_or_non_numeric_values() -> None:
    unavailable = State(
        "sensor.hourly_price",
        "unavailable",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )
    non_numeric = State(
        "sensor.hourly_price",
        "n/a",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )

    assert _validate_energy_price_state(unavailable) == "invalid_entity"
    assert _validate_energy_price_state(non_numeric) == "invalid_value"


def test_price_sensor_rejects_wrong_unit_or_missing_statistics() -> None:
    wrong_unit = State(
        "sensor.hourly_price",
        "0.124",
        {"unit_of_measurement": "€/MWh", "state_class": "measurement"},
    )
    no_history = State(
        "sensor.hourly_price",
        "0.124",
        {"unit_of_measurement": "€/kWh"},
    )

    assert _validate_energy_price_state(wrong_unit) == "invalid_unit"
    assert _validate_energy_price_state(no_history) == "no_statistics"


def test_tariff_sensor_validates_expected_units_and_history() -> None:
    daily_charge = State(
        "sensor.daily_power_charge",
        "0.45",
        {"unit_of_measurement": "€/day", "state_class": "measurement"},
    )
    percentage = State(
        "sensor.vat_rate",
        "21",
        {"unit_of_measurement": "%", "state_class": "measurement"},
    )
    power_rate = State(
        "sensor.power_rate",
        "0.12",
        {"unit_of_measurement": "€/kW·día", "state_class": "measurement"},
    )
    invalid_power_rate = State(
        "sensor.power_rate",
        "0.12",
        {"unit_of_measurement": "€/kWh", "state_class": "measurement"},
    )

    assert _validate_tariff_sensor_state(daily_charge, frozenset({"€/day"})) is None
    assert _validate_tariff_sensor_state(percentage, frozenset({"%"})) is None
    assert (
        _validate_tariff_sensor_state(
            power_rate, frozenset({"€/kW·día"})
        )
        is None
    )
    assert (
        _validate_tariff_sensor_state(
            invalid_power_rate, frozenset({"€/kW/day"})
        )
        == "invalid_unit"
    )


def test_cnmc_postal_code_is_required_only_after_opt_in() -> None:
    assert _validate_cnmc_postal_code(False, "") is None
    assert _validate_cnmc_postal_code(True, "28013") is None
    assert _validate_cnmc_postal_code(True, "12A") == "invalid_postal_code"
