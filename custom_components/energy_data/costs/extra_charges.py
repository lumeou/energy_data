"""Models and validation for user-configured tariff charges."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ChargeBasis(StrEnum):
    """How a configured charge sensor's hourly value is interpreted."""

    PER_KWH = "per_kwh"
    PER_DAY = "per_day"


@dataclass(frozen=True, slots=True)
class ConfiguredAdditionalCharge:
    """A user-configured charge source and its calculation rules."""

    charge_id: str
    name: str
    entity_id: str
    basis: ChargeBasis
    electricity_taxable: bool


def parse_configured_additional_charges(
    value: object,
) -> tuple[ConfiguredAdditionalCharge, ...]:
    """Parse saved options and reject malformed or duplicate charge records."""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Additional charges must be a list")

    charges: list[ConfiguredAdditionalCharge] = []
    charge_ids: set[str] = set()
    names: set[str] = set()
    for raw_charge in value:
        if not isinstance(raw_charge, dict):
            raise ValueError("An additional charge must be an object")

        charge_id = raw_charge.get("id")
        name = raw_charge.get("name")
        entity_id = raw_charge.get("entity_id")
        raw_basis = raw_charge.get("basis")
        electricity_taxable = raw_charge.get("electricity_taxable")
        if (
            not isinstance(charge_id, str)
            or not charge_id
            or not isinstance(name, str)
            or not name.strip()
            or len(name.strip()) > 64
            or not isinstance(entity_id, str)
            or not entity_id.startswith("sensor.")
            or not isinstance(raw_basis, str)
            or type(electricity_taxable) is not bool
        ):
            raise ValueError("An additional charge has invalid fields")
        try:
            basis = ChargeBasis(raw_basis)
        except ValueError as err:
            raise ValueError("An additional charge has an invalid basis") from err

        normalized_name = name.strip().casefold()
        if charge_id in charge_ids or normalized_name in names:
            raise ValueError("Additional charge IDs and names must be unique")
        charge_ids.add(charge_id)
        names.add(normalized_name)
        charges.append(
            ConfiguredAdditionalCharge(
                charge_id=charge_id,
                name=name.strip(),
                entity_id=entity_id,
                basis=basis,
                electricity_taxable=electricity_taxable,
            )
        )
    return tuple(charges)


def serialize_configured_additional_charges(
    charges: tuple[ConfiguredAdditionalCharge, ...],
) -> list[dict[str, Any]]:
    """Return additional charges in a ConfigEntry-options-safe shape."""
    return [
        {
            "id": charge.charge_id,
            "name": charge.name,
            "entity_id": charge.entity_id,
            "basis": charge.basis.value,
            "electricity_taxable": charge.electricity_taxable,
        }
        for charge in charges
    ]
