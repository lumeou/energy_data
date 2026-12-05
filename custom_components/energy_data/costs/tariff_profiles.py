"""Models and validation for user-configured tariff profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..const import (
    OPT_ADDITIONAL_CHARGES,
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
from .extra_charges import (
    ConfiguredAdditionalCharge,
    parse_configured_additional_charges,
    serialize_configured_additional_charges,
)

DEFAULT_TARIFF_PROFILE_ID = "default"
DEFAULT_TARIFF_PROFILE_NAME = "Tarifa principal"

_PROFILE_ENTITY_OPTIONS = (
    ("energy_price", OPT_ENERGY_PRICE_ENTITY),
    ("power_charge", OPT_POWER_CHARGE_ENTITY),
    ("meter_rent", OPT_METER_RENT_ENTITY),
    ("social_bonus", OPT_SOCIAL_BONUS_ENTITY),
    ("electricity_tax", OPT_ELECTRICITY_TAX_ENTITY),
    ("vat", OPT_VAT_ENTITY),
    ("export_compensation", OPT_EXPORT_COMPENSATION_ENTITY),
)


@dataclass(frozen=True, slots=True)
class ConfiguredTariffProfile:
    """A named collection of sensor inputs used for one tariff estimate."""

    profile_id: str
    name: str
    energy_price_entity: str | None
    power_charge_entity: str | None
    meter_rent_entity: str | None
    social_bonus_entity: str | None
    electricity_tax_entity: str | None
    vat_entity: str | None
    export_compensation_entity: str | None
    additional_charges: tuple[ConfiguredAdditionalCharge, ...]

    @property
    def configured_entities(self) -> dict[str, str]:
        """Return configured sensor entities keyed by calculator concept."""
        return {
            concept: entity_id
            for concept, option in _PROFILE_ENTITY_OPTIONS
            if (entity_id := getattr(self, option)) is not None
        }


def parse_configured_tariff_profiles(
    options: dict[str, Any],
) -> tuple[ConfiguredTariffProfile, ...]:
    """Read profile options, wrapping the previous single-tariff format."""
    default_name = options.get(OPT_TARIFF_PROFILE_NAME, DEFAULT_TARIFF_PROFILE_NAME)
    default = _parse_profile(
        {
            "id": DEFAULT_TARIFF_PROFILE_ID,
            "name": default_name,
            **{option: options.get(option) for _, option in _PROFILE_ENTITY_OPTIONS},
            OPT_ADDITIONAL_CHARGES: options.get(OPT_ADDITIONAL_CHARGES, []),
        },
        allow_unconfigured=True,
    )

    raw_profiles = options.get(OPT_TARIFF_PROFILES, [])
    if not isinstance(raw_profiles, list):
        raise ValueError("Tariff profiles must be a list")
    profiles = [default]
    profiles.extend(_parse_profile(raw_profile) for raw_profile in raw_profiles)

    profile_ids: set[str] = set()
    profile_names: set[str] = set()
    for profile in profiles:
        normalized_name = profile.name.casefold()
        if profile.profile_id in profile_ids or normalized_name in profile_names:
            raise ValueError("Tariff profile IDs and names must be unique")
        profile_ids.add(profile.profile_id)
        profile_names.add(normalized_name)
    return tuple(profiles)


def serialize_configured_tariff_profile(
    profile: ConfiguredTariffProfile,
) -> dict[str, Any]:
    """Return one additional profile in a ConfigEntry-options-safe shape."""
    serialized: dict[str, Any] = {"id": profile.profile_id, "name": profile.name}
    for _, option in _PROFILE_ENTITY_OPTIONS:
        entity_id = getattr(profile, option)
        if entity_id is not None:
            serialized[option] = entity_id
    serialized[OPT_ADDITIONAL_CHARGES] = serialize_configured_additional_charges(
        profile.additional_charges
    )
    return serialized


def _parse_profile(
    raw_profile: object, *, allow_unconfigured: bool = False
) -> ConfiguredTariffProfile:
    if not isinstance(raw_profile, dict):
        raise ValueError("A tariff profile must be an object")

    profile_id = raw_profile.get("id")
    name = raw_profile.get("name")
    if (
        not isinstance(profile_id, str)
        or not profile_id
        or not isinstance(name, str)
        or not name.strip()
        or len(name.strip()) > 64
    ):
        raise ValueError("A tariff profile has invalid identity fields")

    entity_values: dict[str, str | None] = {}
    for _, option in _PROFILE_ENTITY_OPTIONS:
        entity_id = raw_profile.get(option)
        if entity_id in (None, ""):
            entity_values[option] = None
        elif isinstance(entity_id, str) and entity_id.startswith("sensor."):
            entity_values[option] = entity_id
        else:
            raise ValueError("A tariff profile has an invalid sensor entity")

    if not allow_unconfigured and not entity_values[OPT_ENERGY_PRICE_ENTITY]:
        raise ValueError("A tariff profile needs an energy-price sensor")

    charges = parse_configured_additional_charges(
        raw_profile.get(OPT_ADDITIONAL_CHARGES)
    )
    return ConfiguredTariffProfile(
        profile_id=profile_id,
        name=name.strip(),
        energy_price_entity=entity_values[OPT_ENERGY_PRICE_ENTITY],
        power_charge_entity=entity_values[OPT_POWER_CHARGE_ENTITY],
        meter_rent_entity=entity_values[OPT_METER_RENT_ENTITY],
        social_bonus_entity=entity_values[OPT_SOCIAL_BONUS_ENTITY],
        electricity_tax_entity=entity_values[OPT_ELECTRICITY_TAX_ENTITY],
        vat_entity=entity_values[OPT_VAT_ENTITY],
        export_compensation_entity=entity_values[OPT_EXPORT_COMPENSATION_ENTITY],
        additional_charges=charges,
    )
