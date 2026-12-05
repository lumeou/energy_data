"""Tariff-profile option parsing tests."""

from __future__ import annotations

import pytest

from custom_components.energy_data.const import (
    OPT_ADDITIONAL_CHARGES,
    OPT_ENERGY_PRICE_ENTITY,
    OPT_TARIFF_PROFILE_NAME,
    OPT_TARIFF_PROFILES,
)
from custom_components.energy_data.costs.tariff_profiles import (
    DEFAULT_TARIFF_PROFILE_ID,
    DEFAULT_TARIFF_PROFILE_NAME,
    parse_configured_tariff_profiles,
)


def test_legacy_tariff_options_become_the_default_profile() -> None:
    """Existing flat options keep their profile and additional-charge identity."""
    profiles = parse_configured_tariff_profiles(
        {
            OPT_ENERGY_PRICE_ENTITY: "sensor.default_price",
            OPT_ADDITIONAL_CHARGES: [
                {
                    "id": "community",
                    "name": "Community fee",
                    "entity_id": "sensor.community_fee",
                    "basis": "per_kwh",
                    "electricity_taxable": True,
                }
            ],
        }
    )

    assert len(profiles) == 1
    assert profiles[0].profile_id == DEFAULT_TARIFF_PROFILE_ID
    assert profiles[0].name == DEFAULT_TARIFF_PROFILE_NAME
    assert profiles[0].configured_entities == {"energy_price": "sensor.default_price"}
    assert profiles[0].additional_charges[0].charge_id == "community"


def test_named_profiles_keep_separate_sensor_and_charge_collections() -> None:
    """Each added profile parses its own inputs without changing the default."""
    profiles = parse_configured_tariff_profiles(
        {
            OPT_TARIFF_PROFILE_NAME: "PVPC",
            OPT_ENERGY_PRICE_ENTITY: "sensor.pvpc_price",
            OPT_TARIFF_PROFILES: [
                {
                    "id": "market-offer",
                    "name": "Market offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.market_price",
                    OPT_ADDITIONAL_CHARGES: [
                        {
                            "id": "service",
                            "name": "Service fee",
                            "entity_id": "sensor.service_fee",
                            "basis": "per_day",
                            "electricity_taxable": False,
                        }
                    ],
                }
            ],
        }
    )

    assert [profile.name for profile in profiles] == ["PVPC", "Market offer"]
    assert profiles[0].configured_entities["energy_price"] == "sensor.pvpc_price"
    assert profiles[1].configured_entities["energy_price"] == "sensor.market_price"
    assert profiles[1].additional_charges[0].charge_id == "service"
    assert profiles[0].additional_charges == ()


@pytest.mark.parametrize(
    "options",
    [
        {
            OPT_TARIFF_PROFILE_NAME: "Offer",
            OPT_TARIFF_PROFILES: [
                {
                    "id": "one",
                    "name": "Offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.price",
                }
            ],
        },
        {
            OPT_TARIFF_PROFILES: [
                {
                    "id": "one",
                    "name": "Offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.price",
                },
                {
                    "id": "two",
                    "name": "offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.other_price",
                },
            ]
        },
        {OPT_TARIFF_PROFILES: [{"id": "empty", "name": "Empty profile"}]},
        {
            OPT_TARIFF_PROFILES: [
                {
                    "id": "bad-entity",
                    "name": "Invalid sensor",
                    OPT_ENERGY_PRICE_ENTITY: "binary_sensor.price",
                }
            ]
        },
    ],
)
def test_invalid_profile_options_are_rejected(options: dict[str, object]) -> None:
    """Duplicate identity and invalid profile sensor data fail explicitly."""
    with pytest.raises(ValueError):
        parse_configured_tariff_profiles(options)
