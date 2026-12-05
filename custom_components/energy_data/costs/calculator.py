"""Pure hourly cost calculation with explicit missing inputs."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class CostComponent(StrEnum):
    """Names of bill components and required inputs."""

    ENERGY = "energy"
    POWER = "power"
    FIXED = "fixed"
    SOCIAL_BONUS = "social_bonus"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class AdditionalChargeAmount:
    """Resolved hourly amount for a user-configured tariff charge."""

    charge_id: str
    amount_eur: Decimal | None


@dataclass(frozen=True, slots=True)
class TaxRule:
    """A tax rate applied to explicitly selected pre-tax components."""

    name: str
    rate: Decimal | None
    applies_to: frozenset[CostComponent]
    applies_to_taxes: frozenset[str] = frozenset()
    applies_to_additional_charges: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class HourlyCostInput:
    """Hourly tariff values already resolved for the reading timestamp."""

    consumption_kwh: Decimal | None
    energy_price_eur_per_kwh: Decimal | None
    required_components: frozenset[CostComponent] = frozenset({CostComponent.ENERGY})
    power_charge_eur: Decimal | None = None
    fixed_charge_eur: Decimal | None = None
    social_bonus_charge_eur: Decimal | None = None
    export_kwh: Decimal | None = None
    export_price_eur_per_kwh: Decimal | None = None
    additional_charges: tuple[AdditionalChargeAmount, ...] = ()
    tax_rules: tuple[TaxRule, ...] = ()


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    """Result of an hourly estimate, including missing coverage."""

    energy_eur: Decimal | None
    power_eur: Decimal | None
    fixed_eur: Decimal | None
    social_bonus_eur: Decimal | None
    export_credit_eur: Decimal | None
    additional_charges_eur: tuple[tuple[str, Decimal | None], ...]
    taxes_eur: tuple[tuple[str, Decimal | None], ...]
    partial_total_eur: Decimal
    total_eur: Decimal | None
    missing: tuple[str, ...]


def calculate_hourly_cost(inputs: HourlyCostInput) -> CostBreakdown:
    """Calculate configured charges without treating missing data as zero."""
    missing: set[str] = set()
    additional_charge_values = {
        charge.charge_id: charge.amount_eur for charge in inputs.additional_charges
    }
    for charge in inputs.additional_charges:
        if charge.amount_eur is None:
            missing.add(f"additional_charge:{charge.charge_id}")

    components: dict[CostComponent, Decimal | None] = {
        CostComponent.ENERGY: None,
        CostComponent.POWER: inputs.power_charge_eur,
        CostComponent.FIXED: inputs.fixed_charge_eur,
        CostComponent.SOCIAL_BONUS: inputs.social_bonus_charge_eur,
        CostComponent.EXPORT: None,
    }

    if inputs.consumption_kwh is None:
        missing.add("consumption")
    elif inputs.energy_price_eur_per_kwh is None:
        if CostComponent.ENERGY in inputs.required_components:
            missing.add("energy_price")
    else:
        components[CostComponent.ENERGY] = (
            inputs.consumption_kwh * inputs.energy_price_eur_per_kwh
        )

    if (
        CostComponent.POWER in inputs.required_components
        and inputs.power_charge_eur is None
    ):
        missing.add("power_charge")
    if (
        CostComponent.FIXED in inputs.required_components
        and inputs.fixed_charge_eur is None
    ):
        missing.add("fixed_charge")
    if (
        CostComponent.SOCIAL_BONUS in inputs.required_components
        and inputs.social_bonus_charge_eur is None
    ):
        missing.add("social_bonus_charge")

    if inputs.export_kwh is not None:
        if inputs.export_kwh != 0 and inputs.export_price_eur_per_kwh is None:
            if CostComponent.EXPORT in inputs.required_components:
                missing.add("export_price")
        elif inputs.export_price_eur_per_kwh is not None:
            components[CostComponent.EXPORT] = (
                -inputs.export_kwh * inputs.export_price_eur_per_kwh
            )
        else:
            components[CostComponent.EXPORT] = Decimal(0)
    elif CostComponent.EXPORT in inputs.required_components:
        missing.add("export_data")

    tax_results: list[tuple[str, Decimal | None]] = []
    tax_values: dict[str, Decimal | None] = {}
    for rule in inputs.tax_rules:
        if rule.rate is None:
            missing.add(f"tax:{rule.name}")
            tax_results.append((rule.name, None))
            tax_values[rule.name] = None
            continue
        taxable = [components[component] for component in rule.applies_to]
        taxable_taxes = [tax_values.get(name) for name in rule.applies_to_taxes]
        taxable_additional_charges = [
            additional_charge_values.get(charge_id)
            for charge_id in rule.applies_to_additional_charges
        ]
        if (
            any(value is None for value in taxable)
            or any(value is None for value in taxable_taxes)
            or any(value is None for value in taxable_additional_charges)
        ):
            missing.add(f"tax_base:{rule.name}")
            tax_results.append((rule.name, None))
            tax_values[rule.name] = None
            continue
        tax_base = sum(
            (
                value
                for value in (
                    *taxable,
                    *taxable_taxes,
                    *taxable_additional_charges,
                )
                if value is not None
            ),
            Decimal(0),
        )
        tax_amount = tax_base * rule.rate
        tax_results.append((rule.name, tax_amount))
        tax_values[rule.name] = tax_amount

    known_charges = [
        *[value for value in components.values() if value is not None],
        *[
            value
            for value in additional_charge_values.values()
            if value is not None
        ],
    ]
    known_taxes = [value for _, value in tax_results if value is not None]
    partial_total = sum((*known_charges, *known_taxes), Decimal(0))
    ordered_missing = tuple(sorted(missing))

    return CostBreakdown(
        energy_eur=components[CostComponent.ENERGY],
        power_eur=components[CostComponent.POWER],
        fixed_eur=components[CostComponent.FIXED],
        social_bonus_eur=components[CostComponent.SOCIAL_BONUS],
        export_credit_eur=components[CostComponent.EXPORT],
        additional_charges_eur=tuple(additional_charge_values.items()),
        taxes_eur=tuple(tax_results),
        partial_total_eur=partial_total,
        total_eur=None if ordered_missing else partial_total,
        missing=ordered_missing,
    )
