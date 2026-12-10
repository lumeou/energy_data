"""Recorder price history and coverage-aware energy-cost summaries."""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite
from typing import TYPE_CHECKING

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period

from .calculator import (
    AdditionalChargeAmount,
    CostBreakdown,
    CostComponent,
    HourlyCostInput,
    TaxRule,
    calculate_hourly_cost,
)
from .extra_charges import ChargeBasis, ConfiguredAdditionalCharge
from .projection import project_calendar_month

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import tzinfo

    from homeassistant.core import HomeAssistant

    from ..models import ConsumptionReading


@dataclass(frozen=True, slots=True)
class EnergyCostSummary:
    """Energy-only cost totals and their complete-day coverage."""

    latest_hour_eur: Decimal | None
    month_complete_days_eur: Decimal | None
    projected_month_eur: Decimal | None
    covered_days: int
    elapsed_days: int
    days_in_month: int
    uncovered_hours: int
    is_partial: bool
    cutoff_date: date | None
    configured: bool
    price_history_available: bool

    @property
    def coverage_state(self) -> str:
        """Return a sensor-safe summary of price and consumption coverage."""
        if not self.configured:
            return "unconfigured"
        if self.elapsed_days == 0:
            return "awaiting_day"
        if not self.price_history_available:
            return "no_price_history"
        return "partial" if self.is_partial else "complete"


@dataclass(frozen=True, slots=True)
class TariffCostSummary:
    """Coverage-aware cost totals for the configured market tariff."""

    latest_hour_eur: Decimal | None
    month_complete_days_eur: Decimal | None
    projected_month_eur: Decimal | None
    month_energy_eur: Decimal | None
    month_power_eur: Decimal | None
    month_fixed_eur: Decimal | None
    month_social_bonus_eur: Decimal | None
    month_export_credit_eur: Decimal | None
    month_additional_charges_eur: Decimal | None
    additional_charge_costs: tuple[tuple[str, Decimal | None], ...]
    month_taxes_eur: Decimal | None
    covered_days: int
    elapsed_days: int
    days_in_month: int
    uncovered_hours: int
    is_partial: bool
    cutoff_date: date | None
    configured: bool
    price_history_available: bool
    daily_costs: tuple[tuple[date, Decimal | None], ...] = ()
    hourly_costs: tuple[tuple[datetime, Decimal | None], ...] = ()
    complete_hourly_costs: tuple[tuple[datetime, Decimal], ...] = ()

    @property
    def coverage_state(self) -> str:
        """Return a sensor-safe summary of configured tariff coverage."""
        if not self.configured:
            return "unconfigured"
        if self.elapsed_days == 0:
            return "awaiting_day"
        if not self.price_history_available:
            return "no_price_history"
        return "partial" if self.is_partial else "complete"


async def async_get_hourly_entity_values(
    hass: HomeAssistant,
    entity_ids: set[str],
    readings: list[ConsumptionReading],
) -> dict[str, dict[int, Decimal]]:
    """Read hourly mean statistics for selected tariff entities."""
    timestamps = [
        item.timestamp.timestamp() for item in readings if item.timestamp is not None
    ]
    if not timestamps or not entity_ids:
        return {}

    start = datetime.fromtimestamp(min(timestamps), UTC)
    end = datetime.fromtimestamp(max(timestamps), UTC) + timedelta(hours=1)
    results = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        end,
        entity_ids,
        "hour",
        None,
        {"mean"},
    )
    values_by_entity: dict[str, dict[int, Decimal]] = {}
    for entity_id, rows in results.items():
        values: dict[int, Decimal] = {}
        for row in rows:
            mean = row.get("mean")
            start_timestamp = row.get("start")
            if (
                not isinstance(start_timestamp, (int, float))
                or isinstance(start_timestamp, bool)
                or not isfinite(start_timestamp)
                or mean is None
            ):
                continue
            try:
                value = Decimal(str(mean))
            except InvalidOperation, ValueError:
                continue
            if value.is_finite():
                values[int(start_timestamp)] = value
        values_by_entity[entity_id] = values
    return values_by_entity


async def async_get_hourly_prices(
    hass: HomeAssistant,
    entity_id: str,
    readings: list[ConsumptionReading],
) -> dict[int, Decimal]:
    """Read hourly mean statistics for one configured energy-price sensor."""
    values = await async_get_hourly_entity_values(hass, {entity_id}, readings)
    return values.get(entity_id, {})


def calculate_energy_cost_summary(
    readings: list[ConsumptionReading],
    hourly_prices: dict[int, Decimal],
    local_today: date,
    timezone: tzinfo,
    *,
    configured: bool,
) -> EnergyCostSummary:
    """Calculate energy-only costs; never treat missing hours as zero."""
    elapsed_days = local_today.day - 1
    expected_costs: dict[date, Decimal | None] = {}
    month_readings: dict[date, list[ConsumptionReading]] = defaultdict(list)

    for reading in readings:
        if (
            reading.local_date.year == local_today.year
            and reading.local_date.month == local_today.month
            and reading.local_date.day <= elapsed_days
        ):
            month_readings[reading.local_date].append(reading)

    uncovered_hours = 0
    for day_number in range(1, elapsed_days + 1):
        day = local_today.replace(day=day_number)
        day_start = datetime.combine(day, time.min, tzinfo=timezone)
        next_day_start = datetime.combine(
            day + timedelta(days=1), time.min, tzinfo=timezone
        )
        expected_hours = int(
            (next_day_start.astimezone(UTC) - day_start.astimezone(UTC)).total_seconds()
            // 3600
        )
        day_readings = month_readings.get(day, [])
        valid_readings = [
            item for item in day_readings if item.is_real and item.timestamp is not None
        ]
        costs: list[Decimal] = []
        for item in valid_readings:
            if item.timestamp is None:
                continue
            price = hourly_prices.get(int(item.timestamp.timestamp()))
            if price is not None:
                costs.append(item.consumption_kwh * price)
        if (
            len(day_readings) == expected_hours
            and len(valid_readings) == expected_hours
            and len(
                {
                    int(item.timestamp.timestamp())
                    for item in valid_readings
                    if item.timestamp is not None
                }
            )
            == expected_hours
            and len(costs) == expected_hours
        ):
            expected_costs[day] = sum(costs, Decimal(0))
        else:
            expected_costs[day] = None
            uncovered_hours += max(expected_hours - len(costs), 1)

    projection = project_calendar_month(
        expected_costs, local_today, elapsed_days=elapsed_days
    )
    latest = max(
        readings,
        key=lambda item: (
            item.local_date,
            item.local_time or "",
            item.local_occurrence,
        ),
        default=None,
    )
    latest_hour_cost = None
    if latest is not None and latest.is_real and latest.timestamp is not None:
        price = hourly_prices.get(int(latest.timestamp.timestamp()))
        if price is not None:
            latest_hour_cost = latest.consumption_kwh * price

    return EnergyCostSummary(
        latest_hour_eur=latest_hour_cost,
        month_complete_days_eur=(
            projection.accumulated_eur if projection.covered_days else None
        ),
        projected_month_eur=projection.projected_eur,
        covered_days=projection.covered_days,
        elapsed_days=projection.elapsed_days,
        days_in_month=projection.days_in_month,
        uncovered_hours=uncovered_hours,
        is_partial=projection.is_partial,
        cutoff_date=(local_today - timedelta(days=1) if elapsed_days else None),
        configured=configured,
        price_history_available=bool(hourly_prices),
    )


def calculate_tariff_cost_summary(
    readings: list[ConsumptionReading],
    hourly_values: Mapping[str, Mapping[int, Decimal]],
    local_today: date,
    timezone: tzinfo,
    *,
    configured_entities: Mapping[str, str],
    additional_charges: tuple[ConfiguredAdditionalCharge, ...] = (),
    legacy_power_rates_configured: bool = False,
    period_start: date | None = None,
    period_end: date | None = None,
) -> TariffCostSummary:
    """Calculate configured costs; absent charge history means not applicable."""
    if (period_start is None) != (period_end is None):
        raise ValueError("period_start and period_end must be provided together")
    if period_start is None:
        target_month = local_today.replace(day=1)
        period_days = tuple(
            local_today.replace(day=day_number)
            for day_number in range(1, local_today.day)
        )
    else:
        assert period_end is not None
        last_period_day = period_end - timedelta(days=1)
        if (
            period_end <= period_start
            or period_start.year != last_period_day.year
            or period_start.month != last_period_day.month
        ):
            raise ValueError("The requested tariff period must fit within one month")
        target_month = period_start.replace(day=1)
        period_days = tuple(
            period_start + timedelta(days=offset)
            for offset in range((period_end - period_start).days)
        )
    elapsed_days = len(period_days)
    days_in_month = calendar.monthrange(target_month.year, target_month.month)[1]
    price_entity_id = configured_entities.get("energy_price")
    period_start_timestamp = (
        datetime.combine(period_days[0], time.min, tzinfo=timezone).astimezone(UTC)
        if period_days
        else None
    )
    period_end_timestamp = (
        datetime.combine(
            period_days[-1] + timedelta(days=1), time.min, tzinfo=timezone
        ).astimezone(UTC)
        if period_days
        else None
    )
    price_history_available = bool(
        price_entity_id
        and period_start_timestamp is not None
        and period_end_timestamp is not None
        and any(
            period_start_timestamp.timestamp() <= timestamp
            < period_end_timestamp.timestamp()
            for timestamp in hourly_values.get(price_entity_id, {})
        )
    )
    if (
        not configured_entities
        and not additional_charges
        and not legacy_power_rates_configured
    ):
        return TariffCostSummary(
            latest_hour_eur=None,
            month_complete_days_eur=None,
            projected_month_eur=None,
            month_energy_eur=None,
            month_power_eur=None,
            month_fixed_eur=None,
            month_social_bonus_eur=None,
            month_export_credit_eur=None,
            month_additional_charges_eur=None,
            additional_charge_costs=(),
            month_taxes_eur=None,
            covered_days=0,
            elapsed_days=elapsed_days,
            days_in_month=days_in_month,
            uncovered_hours=0,
            is_partial=elapsed_days > 0,
            cutoff_date=period_days[-1] if period_days else None,
            configured=False,
            price_history_available=False,
            daily_costs=tuple((day, None) for day in period_days),
        )

    required_components: set[CostComponent] = set()
    if "energy_price" in configured_entities:
        required_components.add(CostComponent.ENERGY)
    if "power_charge" in configured_entities or legacy_power_rates_configured:
        required_components.add(CostComponent.POWER)
    if "meter_rent" in configured_entities:
        required_components.add(CostComponent.FIXED)
    if "social_bonus" in configured_entities:
        required_components.add(CostComponent.SOCIAL_BONUS)
    if "export_compensation" in configured_entities:
        required_components.add(CostComponent.EXPORT)

    def hourly_value(name: str, timestamp: int) -> Decimal | None:
        entity_id = configured_entities.get(name)
        if entity_id is None:
            return None
        return hourly_values.get(entity_id, {}).get(timestamp)

    def hourly_cost(
        reading: ConsumptionReading,
    ) -> tuple[Decimal | None, CostBreakdown | None]:
        if reading.timestamp is None:
            return None, None
        timestamp = int(reading.timestamp.timestamp())
        day_start = datetime.combine(reading.local_date, time.min, tzinfo=timezone)
        next_day_start = datetime.combine(
            reading.local_date + timedelta(days=1), time.min, tzinfo=timezone
        )
        hours_in_day = int(
            (
                next_day_start.astimezone(UTC) - day_start.astimezone(UTC)
            ).total_seconds()
            // 3600
        )
        divisor = Decimal(hours_in_day)
        power_charge = hourly_value("power_charge", timestamp)
        if "power_charge" in configured_entities:
            power_charge = power_charge / divisor if power_charge is not None else None

        fixed_charge = hourly_value("meter_rent", timestamp)
        if "meter_rent" in configured_entities:
            fixed_charge = fixed_charge / divisor if fixed_charge is not None else None
        social_bonus = hourly_value("social_bonus", timestamp)
        if "social_bonus" in configured_entities:
            social_bonus = social_bonus / divisor if social_bonus is not None else None

        configured_pre_tax_components = frozenset(
            component
            for name, component in (
                ("energy_price", CostComponent.ENERGY),
                ("power_charge", CostComponent.POWER),
                ("meter_rent", CostComponent.FIXED),
                ("social_bonus", CostComponent.SOCIAL_BONUS),
                ("export_compensation", CostComponent.EXPORT),
            )
            if name in configured_entities
        )
        # A charge sensor's missing value means it does not apply to that interval.
        additional_charge_amounts = tuple(
            AdditionalChargeAmount(
                charge_id=charge.charge_id,
                amount_eur=(
                    value * reading.consumption_kwh
                    if charge.basis is ChargeBasis.PER_KWH
                    else value / divisor
                )
                if (
                    value := hourly_values.get(charge.entity_id, {}).get(timestamp)
                )
                is not None
                else Decimal(0),
            )
            for charge in additional_charges
        )
        electricity_tax_rate = hourly_value("electricity_tax", timestamp)
        vat_rate = hourly_value("vat", timestamp)
        tax_rules: list[TaxRule] = []
        if "electricity_tax" in configured_entities:
            electricity_tax_base = frozenset(
                component
                for component in configured_pre_tax_components
                if component is not CostComponent.FIXED
            )
            tax_rules.append(
                TaxRule(
                    name="electricity_tax",
                    rate=(
                        electricity_tax_rate / Decimal(100)
                        if electricity_tax_rate is not None
                        else None
                    ),
                    applies_to=electricity_tax_base,
                    applies_to_additional_charges=frozenset(
                        charge.charge_id
                        for charge in additional_charges
                        if charge.electricity_taxable
                    ),
                )
            )
        if "vat" in configured_entities:
            tax_rules.append(
                TaxRule(
                    name="vat",
                    rate=vat_rate / Decimal(100) if vat_rate is not None else None,
                    applies_to=configured_pre_tax_components,
                    applies_to_taxes=(
                        frozenset({"electricity_tax"})
                        if "electricity_tax" in configured_entities
                        else frozenset()
                    ),
                    applies_to_additional_charges=frozenset(
                        charge.charge_id for charge in additional_charges
                    ),
                )
            )

        result = calculate_hourly_cost(
            HourlyCostInput(
                consumption_kwh=reading.consumption_kwh,
                energy_price_eur_per_kwh=hourly_value("energy_price", timestamp),
                required_components=frozenset(required_components),
                power_charge_eur=power_charge,
                fixed_charge_eur=fixed_charge,
                social_bonus_charge_eur=social_bonus,
                export_kwh=reading.surplus_kwh,
                export_price_eur_per_kwh=hourly_value(
                    "export_compensation", timestamp
                ),
                additional_charges=additional_charge_amounts,
                tax_rules=tuple(tax_rules),
            )
        )
        return result.total_eur, result

    included_days = set(period_days)
    month_readings: dict[date, list[ConsumptionReading]] = defaultdict(list)
    for reading in readings:
        if reading.local_date in included_days:
            month_readings[reading.local_date].append(reading)

    daily_totals: dict[date, Decimal | None] = {}
    daily_components: dict[date, dict[str, Decimal]] = {}
    hourly_costs: list[tuple[datetime, Decimal | None]] = []
    complete_hourly_costs: list[tuple[datetime, Decimal]] = []
    uncovered_hours = 0
    for day in period_days:
        day_start = datetime.combine(day, time.min, tzinfo=timezone)
        next_day_start = datetime.combine(
            day + timedelta(days=1), time.min, tzinfo=timezone
        )
        expected_hours = int(
            (
                next_day_start.astimezone(UTC) - day_start.astimezone(UTC)
            ).total_seconds()
            // 3600
        )
        day_readings = month_readings.get(day, [])
        valid_readings = [
            reading
            for reading in day_readings
            if reading.is_real and reading.timestamp is not None
        ]
        reading_results = [
            (reading, result)
            for reading in valid_readings
            if (result := hourly_cost(reading)[1]) is not None
        ]
        for reading, result in reading_results:
            assert reading.timestamp is not None
            hourly_costs.append((reading.timestamp, result.total_eur))
        results = [result for _, result in reading_results]
        complete_results = [
            result for result in results if result.total_eur is not None
        ]
        if (
            len(day_readings) == expected_hours
            and len(valid_readings) == expected_hours
            and len(
                {
                    int(reading.timestamp.timestamp())
                    for reading in valid_readings
                    if reading.timestamp is not None
                }
            )
            == expected_hours
            and len(complete_results) == expected_hours
        ):
            daily_totals[day] = sum(
                (
                    result.total_eur
                    for result in complete_results
                    if result.total_eur is not None
                ),
                Decimal(0),
            )
            complete_hourly_costs.extend(
                (reading.timestamp, result.total_eur)
                for reading, result in reading_results
                if reading.timestamp is not None and result.total_eur is not None
            )
            daily_components[day] = {
                "energy": sum(
                    (result.energy_eur or Decimal(0) for result in complete_results),
                    Decimal(0),
                ),
                "power": sum(
                    (result.power_eur or Decimal(0) for result in complete_results),
                    Decimal(0),
                ),
                "fixed": sum(
                    (result.fixed_eur or Decimal(0) for result in complete_results),
                    Decimal(0),
                ),
                "social_bonus": sum(
                    (
                        result.social_bonus_eur or Decimal(0)
                        for result in complete_results
                    ),
                    Decimal(0),
                ),
                "export_credit": sum(
                    (
                        result.export_credit_eur or Decimal(0)
                        for result in complete_results
                    ),
                    Decimal(0),
                ),
                "taxes": sum(
                    (
                        amount or Decimal(0)
                        for result in complete_results
                        for _, amount in result.taxes_eur
                    ),
                    Decimal(0),
                ),
                "additional_charges": sum(
                    (
                        amount or Decimal(0)
                        for result in complete_results
                        for _, amount in result.additional_charges_eur
                    ),
                    Decimal(0),
                ),
                **{
                    f"additional_charge:{charge.charge_id}": sum(
                        (
                            amount or Decimal(0)
                            for result in complete_results
                            for charge_id, amount in result.additional_charges_eur
                            if charge_id == charge.charge_id
                        ),
                        Decimal(0),
                    )
                    for charge in additional_charges
                },
            }
        else:
            daily_totals[day] = None
            uncovered_hours += max(expected_hours - len(complete_results), 1)

    if period_start is None:
        projection = project_calendar_month(
            daily_totals, local_today, elapsed_days=elapsed_days
        )
        covered_days = projection.covered_days
        accumulated_cost = projection.accumulated_eur
        projected_cost = projection.projected_eur
        is_partial = projection.is_partial
    else:
        covered_days = sum(cost is not None for cost in daily_totals.values())
        accumulated_cost = sum(
            (cost for cost in daily_totals.values() if cost is not None), Decimal(0)
        )
        projected_cost = None
        is_partial = covered_days < elapsed_days
    latest = max(
        readings,
        key=lambda item: (
            item.local_date,
            item.local_time or "",
            item.local_occurrence,
        ),
        default=None,
    )
    latest_cost = None
    if latest is not None and latest.is_real and latest.timestamp is not None:
        latest_cost, _ = hourly_cost(latest)

    covered_components = [
        daily_components[day]
        for day in daily_totals
        if daily_totals[day] is not None
    ]

    def month_component(name: str, enabled: bool) -> Decimal | None:
        if not covered_components or not enabled:
            return None
        return sum(
            (components[name] for components in covered_components), Decimal(0)
        )

    additional_charge_costs = tuple(
        (
            charge.charge_id,
            month_component(f"additional_charge:{charge.charge_id}", True),
        )
        for charge in additional_charges
    )

    return TariffCostSummary(
        latest_hour_eur=latest_cost,
        month_complete_days_eur=(
            accumulated_cost if covered_days else None
        ),
        projected_month_eur=projected_cost,
        month_energy_eur=month_component(
            "energy", "energy_price" in configured_entities
        ),
        month_power_eur=month_component(
            "power", "power_charge" in configured_entities
        ),
        month_fixed_eur=month_component("fixed", "meter_rent" in configured_entities),
        month_social_bonus_eur=month_component(
            "social_bonus", "social_bonus" in configured_entities
        ),
        month_export_credit_eur=month_component(
            "export_credit", "export_compensation" in configured_entities
        ),
        month_additional_charges_eur=month_component(
            "additional_charges", bool(additional_charges)
        ),
        additional_charge_costs=additional_charge_costs,
        month_taxes_eur=month_component(
            "taxes",
            any(key in configured_entities for key in ("electricity_tax", "vat")),
        ),
        covered_days=covered_days,
        elapsed_days=elapsed_days,
        days_in_month=days_in_month,
        uncovered_hours=uncovered_hours,
        is_partial=is_partial,
        cutoff_date=period_days[-1] if period_days else None,
        configured=True,
        price_history_available=price_history_available,
        daily_costs=tuple((day, daily_totals[day]) for day in period_days),
        hourly_costs=tuple(
            sorted(hourly_costs, key=lambda item: item[0].timestamp())
        ),
        complete_hourly_costs=tuple(
            sorted(complete_hourly_costs, key=lambda item: item[0].timestamp())
        ),
    )
