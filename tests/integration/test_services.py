"""Response actions exposed by the integration."""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.energy_data import async_setup
from custom_components.energy_data.const import DOMAIN
from custom_components.energy_data.coordinator import TariffProfileHistory
from custom_components.energy_data.costs.history_series import (
    TariffCostHistory,
    TariffHistoryRow,
)


async def test_historical_cost_action_returns_json_serializable_profile_rows(
    hass,
) -> None:
    """The registered response action returns the requested history shape."""
    row = TariffHistoryRow(
        start=datetime(2026, 12, 1, tzinfo=ZoneInfo("Europe/Madrid")),
        end=datetime(2026, 12, 2, tzinfo=ZoneInfo("Europe/Madrid")),
        days=1,
        covered_days=1,
        expected_days=1,
        consumption_kwh=Decimal("3"),
        known_consumption_kwh=Decimal("3"),
        kwh_per_day=Decimal("3"),
        cost_eur=Decimal("0.60"),
        complete_days_cost_eur=Decimal("0.60"),
        cents_per_kwh=Decimal(20),
        eur_per_day=Decimal("0.60"),
        coverage="complete",
        consumption_coverage="complete",
        cost_coverage="complete",
        uncovered_hours=0,
    )
    coordinator = SimpleNamespace(
        async_get_tariff_history=AsyncMock(
            return_value=(
                date(2026, 12, 1),
                date(2026, 12, 1),
                (
                    TariffProfileHistory(
                        "default",
                        "Main tariff",
                        "energy_data:test_cost",
                        TariffCostHistory((row,), ()),
                    ),
                ),
            )
        )
    )
    entry = SimpleNamespace(runtime_data=coordinator)
    await async_setup(hass, {})

    with patch(
        "custom_components.energy_data.services.service.async_get_config_entry",
        return_value=entry,
    ):
        response = await hass.services.async_call(
            DOMAIN,
            "get_historical_costs",
            {
                "config_entry_id": "entry-id",
                "period": "daily",
                "profile_id": "default",
            },
            blocking=True,
            return_response=True,
        )

    assert response == {
        "period": "daily",
        "start_date": "2026-12-01",
        "end_date": "2026-12-01",
        "profiles": [
            {
                "profile_id": "default",
                "profile_name": "Main tariff",
                "statistic_id": "energy_data:test_cost",
                "rows": [
                    {
                        "start": "2026-12-01T00:00:00+01:00",
                        "end": "2026-12-02T00:00:00+01:00",
                        "days": 1,
                        "covered_days": 1,
                        "expected_days": 1,
                        "consumption_kwh": 3.0,
                        "known_consumption_kwh": 3.0,
                        "kwh_per_day": 3.0,
                        "cost_eur": 0.6,
                        "complete_days_cost_eur": 0.6,
                        "cents_per_kwh": 20.0,
                        "eur_per_day": 0.6,
                        "coverage": "complete",
                        "consumption_coverage": "complete",
                        "cost_coverage": "complete",
                        "uncovered_hours": 0,
                        "measurement_quality": None,
                    }
                ],
            }
        ],
    }
    coordinator.async_get_tariff_history.assert_awaited_once_with(
        "daily", None, None, "default"
    )


async def test_historical_cost_action_requires_dates_for_hourly_queries(hass) -> None:
    await async_setup(hass, {})

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "get_historical_costs",
            {"config_entry_id": "entry-id", "period": "hourly"},
            blocking=True,
            return_response=True,
        )
    assert err.value.translation_key == "hourly_range_required"
