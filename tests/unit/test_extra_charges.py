"""Tests for persisted additional-charge option validation."""

from typing import Any

import pytest

from custom_components.energy_data.costs.extra_charges import (
    ChargeBasis,
    ConfiguredAdditionalCharge,
    parse_configured_additional_charges,
    serialize_configured_additional_charges,
)


def _charge(**updates: Any) -> dict[str, Any]:
    return {
        "id": "community",
        "name": "Community charge",
        "entity_id": "sensor.community_charge",
        "basis": "per_kwh",
        "electricity_taxable": True,
        **updates,
    }


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (42, "must be a list"),
        ([None], "must be an object"),
        ([_charge(id="")], "invalid fields"),
        ([_charge(name="  ")], "invalid fields"),
        ([_charge(entity_id="switch.community_charge")], "invalid fields"),
        ([_charge(electricity_taxable="true")], "invalid fields"),
        ([_charge(basis="monthly")], "invalid basis"),
        ([_charge(), _charge(id="other")], "must be unique"),
        ([_charge(), _charge(id="other", name=" COMMUNITY CHARGE ")], "must be unique"),
    ],
)
def test_malformed_persisted_charges_are_rejected(
    value: object, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        parse_configured_additional_charges(value)


def test_charge_options_round_trip_with_normalized_display_values() -> None:
    charge = ConfiguredAdditionalCharge(
        charge_id="community",
        name="Community charge",
        entity_id="sensor.community_charge",
        basis=ChargeBasis.PER_KWH,
        electricity_taxable=True,
    )

    serialized = serialize_configured_additional_charges((charge,))

    assert serialized == [_charge()]
    assert parse_configured_additional_charges(serialized) == (charge,)
