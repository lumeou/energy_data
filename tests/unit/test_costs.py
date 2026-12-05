"""Tests for provider-independent cost and projection rules."""

from datetime import date
from decimal import Decimal

import pytest

from custom_components.energy_data.costs.calculator import (
    AdditionalChargeAmount,
    CostComponent,
    HourlyCostInput,
    TaxRule,
    calculate_hourly_cost,
)
from custom_components.energy_data.costs.projection import project_calendar_month


def test_unrequired_energy_input_does_not_make_total_partial() -> None:
    """Energy is omitted when the caller does not require that component."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("2"),
            energy_price_eur_per_kwh=None,
            required_components=frozenset(),
        )
    )

    assert result.energy_eur is None
    assert result.total_eur == Decimal(0)
    assert result.missing == ()


def test_missing_required_components_and_tax_bases_remain_explicit() -> None:
    """Missing rates, amounts, and tax bases are not treated as zero."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=None,
            required_components=frozenset(
                {
                    CostComponent.ENERGY,
                    CostComponent.POWER,
                    CostComponent.FIXED,
                    CostComponent.SOCIAL_BONUS,
                    CostComponent.EXPORT,
                }
            ),
            tax_rules=(
                TaxRule(
                    name="electricity",
                    rate=None,
                    applies_to=frozenset({CostComponent.ENERGY}),
                ),
                TaxRule(
                    name="vat",
                    rate=Decimal("0.21"),
                    applies_to=frozenset({CostComponent.POWER}),
                    applies_to_additional_charges=frozenset({"missing"}),
                ),
            ),
        )
    )

    assert result.total_eur is None
    assert result.missing == (
        "energy_price",
        "export_data",
        "fixed_charge",
        "power_charge",
        "social_bonus_charge",
        "tax:electricity",
        "tax_base:vat",
    )
    assert result.taxes_eur == (("electricity", None), ("vat", None))


def test_zero_export_does_not_require_a_compensation_price() -> None:
    """A measured zero export has no missing compensation cost."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=Decimal("0.2"),
            required_components=frozenset({CostComponent.ENERGY, CostComponent.EXPORT}),
            export_kwh=Decimal(0),
        )
    )

    assert result.export_credit_eur == Decimal(0)
    assert result.total_eur == Decimal("0.2")
    assert result.missing == ()


def test_missing_energy_price_produces_partial_not_zero_cost() -> None:
    """A missing selected price must not appear as a valid zero estimate."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("2"),
            energy_price_eur_per_kwh=None,
        )
    )

    assert result.energy_eur is None
    assert result.total_eur is None
    assert result.missing == ("energy_price",)


def test_hourly_cost_applies_only_explicitly_configured_tax_bases() -> None:
    """Tax rules use their declared base rather than guessed legal defaults."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("2"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            required_components=frozenset({CostComponent.ENERGY, CostComponent.POWER}),
            power_charge_eur=Decimal("0.10"),
            tax_rules=(
                TaxRule(
                    name="electricity",
                    rate=Decimal("0.05"),
                    applies_to=frozenset({CostComponent.ENERGY, CostComponent.POWER}),
                ),
            ),
        )
    )

    assert result.energy_eur == Decimal("0.40")
    assert result.power_eur == Decimal("0.10")
    assert result.taxes_eur == (("electricity", Decimal("0.0250")),)
    assert result.total_eur == Decimal("0.5250")


def test_additional_charges_have_independent_electricity_taxability() -> None:
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("2"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            additional_charges=(
                AdditionalChargeAmount("community", Decimal("0.50")),
                AdditionalChargeAmount("other", Decimal("0.20")),
            ),
            tax_rules=(
                TaxRule(
                    name="electricity",
                    rate=Decimal("0.10"),
                    applies_to=frozenset({CostComponent.ENERGY}),
                    applies_to_additional_charges=frozenset({"community"}),
                ),
                TaxRule(
                    name="vat",
                    rate=Decimal("0.21"),
                    applies_to=frozenset({CostComponent.ENERGY}),
                    applies_to_taxes=frozenset({"electricity"}),
                    applies_to_additional_charges=frozenset(
                        {"community", "other"}
                    ),
                ),
            ),
        )
    )

    assert result.additional_charges_eur == (
        ("community", Decimal("0.50")),
        ("other", Decimal("0.20")),
    )
    assert result.taxes_eur == (
        ("electricity", Decimal("0.0900")),
        ("vat", Decimal("0.249900")),
    )
    assert result.total_eur == Decimal("1.439900")


def test_missing_additional_charge_history_is_not_treated_as_zero() -> None:
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            additional_charges=(
                AdditionalChargeAmount("community", None),
            ),
        )
    )

    assert result.total_eur is None
    assert result.missing == ("additional_charge:community",)


def test_hourly_cost_calculates_export_credit_and_tax_on_tax() -> None:
    """Tariff taxes include only declared components and preceding taxes."""
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            required_components=frozenset(
                {
                    CostComponent.ENERGY,
                    CostComponent.POWER,
                    CostComponent.FIXED,
                    CostComponent.SOCIAL_BONUS,
                    CostComponent.EXPORT,
                }
            ),
            power_charge_eur=Decimal("0.10"),
            fixed_charge_eur=Decimal("0.02"),
            social_bonus_charge_eur=Decimal("0.03"),
            export_kwh=Decimal("0.1"),
            export_price_eur_per_kwh=Decimal("0.05"),
            tax_rules=(
                TaxRule(
                    name="electricity",
                    rate=Decimal("0.10"),
                    applies_to=frozenset(
                        {
                            CostComponent.ENERGY,
                            CostComponent.POWER,
                            CostComponent.SOCIAL_BONUS,
                            CostComponent.EXPORT,
                        }
                    ),
                ),
                TaxRule(
                    name="vat",
                    rate=Decimal("0.21"),
                    applies_to=frozenset(
                        {
                            CostComponent.ENERGY,
                            CostComponent.POWER,
                            CostComponent.FIXED,
                            CostComponent.SOCIAL_BONUS,
                            CostComponent.EXPORT,
                        }
                    ),
                    applies_to_taxes=frozenset({"electricity"}),
                ),
            ),
        )
    )

    assert result.energy_eur == Decimal("0.20")
    assert result.power_eur == Decimal("0.10")
    assert result.fixed_eur == Decimal("0.02")
    assert result.social_bonus_eur == Decimal("0.03")
    assert result.export_credit_eur == Decimal("-0.005")
    assert result.taxes_eur == (
        ("electricity", Decimal("0.0325")),
        ("vat", Decimal("0.079275")),
    )
    assert result.total_eur == Decimal("0.456775")


def test_missing_configured_social_bonus_is_not_treated_as_zero() -> None:
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            required_components=frozenset(
                {CostComponent.ENERGY, CostComponent.SOCIAL_BONUS}
            ),
        )
    )

    assert result.social_bonus_eur is None
    assert result.total_eur is None
    assert result.missing == ("social_bonus_charge",)


def test_missing_export_price_is_partial_when_export_data_is_nonzero() -> None:
    result = calculate_hourly_cost(
        HourlyCostInput(
            consumption_kwh=Decimal("1"),
            energy_price_eur_per_kwh=Decimal("0.20"),
            required_components=frozenset(
                {CostComponent.ENERGY, CostComponent.EXPORT}
            ),
            export_kwh=Decimal("0.1"),
        )
    )

    assert result.export_credit_eur is None
    assert result.total_eur is None
    assert result.missing == ("export_price",)


def test_month_projection_ignores_uncovered_and_future_days() -> None:
    """Projection divides only by complete covered days in the current month."""
    result = project_calendar_month(
        {
            date(2026, 12, 1): Decimal("10"),
            date(2026, 12, 2): None,
            date(2026, 12, 3): Decimal("20"),
            date(2026, 12, 5): Decimal("100"),
            date(2026, 11, 30): Decimal("500"),
        },
        date(2026, 12, 3),
    )

    assert result.accumulated_eur == Decimal("30")
    assert result.covered_days == 2
    assert result.elapsed_days == 3
    assert result.days_in_month == 31
    assert result.projected_eur == Decimal("465")
    assert result.is_partial


def test_month_projection_has_no_projection_without_coverage() -> None:
    result = project_calendar_month({}, date(2026, 2, 1))

    assert result.accumulated_eur == Decimal(0)
    assert result.projected_eur is None
    assert result.is_partial


def test_month_projection_rejects_elapsed_days_outside_current_month() -> None:
    with pytest.raises(ValueError, match="elapsed_days"):
        project_calendar_month({}, date(2026, 2, 1), elapsed_days=29)
