"""Home Assistant actions for historical tariff-cost queries."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import probatio
import voluptuous as vol
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service

from .const import DOMAIN

if TYPE_CHECKING:
    from decimal import Decimal

    from homeassistant.util.json import JsonObjectType

    from .coordinator import EnergyDataCoordinator
    from .costs.history_series import HistoryGranularity, TariffHistoryRow

GET_HISTORICAL_COSTS_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        probatio.Required("period"): vol.In(("hourly", "daily", "monthly")),
        probatio.Optional("start_date"): cv.string,
        probatio.Optional("end_date"): cv.string,
        probatio.Optional("profile_id"): cv.string,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register actions offered by the integration."""

    async def async_get_historical_costs(call: ServiceCall) -> ServiceResponse:
        period: HistoryGranularity = call.data["period"]
        start_date = _parse_date(call.data.get("start_date"), "start_date")
        end_date = _parse_date(call.data.get("end_date"), "end_date")
        if period == "hourly" and (start_date is None or end_date is None):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="hourly_range_required",
            )
        if (
            start_date is not None
            and end_date is not None
            and start_date > end_date
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_date_range",
            )

        entry = service.async_get_config_entry(
            hass, DOMAIN, call.data[ATTR_CONFIG_ENTRY_ID]
        )
        coordinator: EnergyDataCoordinator = entry.runtime_data
        try:
            resolved_start, resolved_end, profiles = (
                await coordinator.async_get_tariff_history(
                    period,
                    start_date,
                    end_date,
                    call.data.get("profile_id"),
                )
            )
        except KeyError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_profile",
            ) from err
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_date_range",
            ) from err

        return {
            "period": period,
            "start_date": resolved_start.isoformat() if resolved_start else None,
            "end_date": resolved_end.isoformat() if resolved_end else None,
            "profiles": [
                {
                    "profile_id": profile.profile_id,
                    "profile_name": profile.name,
                    "statistic_id": profile.statistic_id,
                    "rows": [_serialize_row(row) for row in profile.history.rows],
                }
                for profile in profiles
            ],
        }

    hass.services.async_register(
        DOMAIN,
        "get_historical_costs",
        async_get_historical_costs,
        schema=GET_HISTORICAL_COSTS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )


def _parse_date(value: object, field: str) -> date | None:
    """Parse an optional ISO calendar date supplied to the action."""
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value) if isinstance(value, str) else None
        if parsed is None or parsed.isoformat() != value:
            raise ValueError("Date must use the YYYY-MM-DD form")
        return parsed
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_date",
            translation_placeholders={"field": field},
        ) from err


def _serialize_row(row: TariffHistoryRow) -> JsonObjectType:
    """Return one row using values that Home Assistant can serialize."""
    return {
        "start": row.start.isoformat(),
        "end": row.end.isoformat(),
        "days": row.days,
        "covered_days": row.covered_days,
        "expected_days": row.expected_days,
        "consumption_kwh": _as_float(row.consumption_kwh),
        "known_consumption_kwh": _as_float(row.known_consumption_kwh),
        "kwh_per_day": _as_float(row.kwh_per_day),
        "cost_eur": _as_float(row.cost_eur),
        "complete_days_cost_eur": _as_float(row.complete_days_cost_eur),
        "cents_per_kwh": _as_float(row.cents_per_kwh),
        "eur_per_day": _as_float(row.eur_per_day),
        "coverage": row.coverage,
        "consumption_coverage": row.consumption_coverage,
        "cost_coverage": row.cost_coverage,
        "uncovered_hours": row.uncovered_hours,
        "measurement_quality": row.measurement_quality,
    }


def _as_float(value: Decimal | None) -> float | None:
    """Convert decimal metrics to the JSON number type used by HA actions."""
    return float(value) if value is not None else None
