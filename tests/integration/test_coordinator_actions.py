"""Coordinator actions that remain offline and require explicit opt-in."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from decimal import Decimal
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.energy_data.api.cnmc.exceptions import (
    CNMCError,
)
from custom_components.energy_data.api.cnmc.models import CNMCBillEstimate
from custom_components.energy_data.const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
    LEGACY_OPT_POWER_PRICE_P1_ENTITY,
    LEGACY_OPT_POWER_PRICE_P2_ENTITY,
    OPT_ADDITIONAL_CHARGES,
    OPT_CNMC_AUTOCONSUMPTION,
    OPT_CNMC_ENABLED,
    OPT_CNMC_POSTAL_CODE,
    OPT_CNMC_PV_INSTALLATION_DATE,
    OPT_CNMC_PV_POWER_KW,
    OPT_ENERGY_PRICE_ENTITY,
    OPT_TARIFF_PROFILES,
)
from custom_components.energy_data.coordinator import (
    EnergyData,
    EnergyDataCoordinator,
)
from custom_components.energy_data.costs.history import (
    calculate_energy_cost_summary,
    calculate_tariff_cost_summary,
)
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    Supply,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


_TIMEZONE = ZoneInfo("Europe/Madrid")
_TODAY = date(2026, 12, 15)
_ESTIMATE = CNMCBillEstimate(
    start_date=date(2026, 11, 1),
    end_date=date(2026, 11, 30),
    total_eur=Decimal("12.34"),
    energy_eur=None,
    power_eur=None,
    rent_eur=None,
    tax_eur=None,
)


def _entry(options: dict[str, object] | None = None) -> ConfigEntry:
    return ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: "synthetic-cups",
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options=options or {},
        source=SOURCE_USER,
        title="Synthetic supply",
        unique_id="synthetic-coordinator-action",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )


def _coordinator(
    hass: HomeAssistant,
    *,
    options: dict[str, object] | None = None,
    client: object | None = None,
) -> EnergyDataCoordinator:
    return EnergyDataCoordinator(
        hass,
        _entry(options),
        provider=SimpleNamespace(),
        supply=Supply("synthetic-cups", "1234", 1),
        cnmc_client=client
        or SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE)),
        timezone=_TIMEZONE,
    )


def _contract(
    power_periods: tuple[Decimal, ...] = (Decimal("4.6"), Decimal("4.6")),
) -> Contract:
    return Contract(
        start_date=date(2020, 1, 1),
        end_date=None,
        marketer="Synthetic marketer",
        distributor_code="1234",
        contracted_power_kw=power_periods,
    )


def _set_data(
    coordinator: EnergyDataCoordinator,
    contracts: tuple[Contract, ...] = (_contract(),),
    consumption: tuple[ConsumptionReading, ...] = (),
) -> None:
    coordinator.async_set_updated_data(
        EnergyData(
            supply=coordinator.supply,
            contracts=contracts,
            consumption=consumption,
            maximum_demand=(),
            last_synced=datetime(2026, 12, 15, tzinfo=_TIMEZONE),
            energy_cost=calculate_energy_cost_summary(
                [], {}, _TODAY, _TIMEZONE, configured=False
            ),
            tariff_cost=calculate_tariff_cost_summary(
                [], {}, _TODAY, _TIMEZONE, configured_entities={}
            ),
        )
    )


def _monthly_readings(
    start_date: date,
    end_date: date,
    *,
    self_consumption: bool = False,
) -> tuple[ConsumptionReading, ...]:
    """Create an exact hourly measured curve for a local calendar period."""
    cursor = datetime.combine(start_date, time.min, tzinfo=_TIMEZONE).astimezone(UTC)
    end = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=_TIMEZONE
    ).astimezone(UTC)
    readings = []
    while cursor < end:
        local = cursor.astimezone(_TIMEZONE)
        readings.append(
            ConsumptionReading(
                timestamp=cursor,
                local_date=local.date(),
                local_time=local.strftime("%H:%M"),
                consumption_kwh=Decimal("0.5"),
                measurement_quality="measured",
                self_consumption_kwh=(Decimal("0.1") if self_consumption else None),
            )
        )
        cursor += timedelta(hours=1)
    return tuple(readings)


def _freeze_datetime(
    monkeypatch: pytest.MonkeyPatch, month: int, day: int = 15
) -> None:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> FrozenDateTime:
            return cls(2026, month, day, tzinfo=tz)

    monkeypatch.setattr(
        "custom_components.energy_data.coordinator.datetime", FrozenDateTime
    )


async def test_cnmc_simulation_requires_explicit_opt_in(hass: HomeAssistant) -> None:
    client = SimpleNamespace(async_calculate_bill=AsyncMock())
    coordinator = _coordinator(hass, client=client)

    with pytest.raises(UpdateFailed, match="not enabled"):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_simulation_requires_loaded_history(hass: HomeAssistant) -> None:
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
    )

    with pytest.raises(UpdateFailed, match="No electricity history"):
        await coordinator.async_simulate_cnmc()


@pytest.mark.parametrize(
    ("postal_code", "contracts"),
    [
        ("12A45", (_contract(),)),
        ("28013", ()),
        ("28013", (_contract((Decimal("4.6"),)),)),
    ],
)
async def test_cnmc_simulation_validates_postal_code_and_contract(
    hass: HomeAssistant,
    postal_code: str,
    contracts: tuple[Contract, ...],
) -> None:
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: postal_code,
        },
    )
    _set_data(coordinator, contracts)

    with pytest.raises(UpdateFailed, match="postal code and two power periods"):
        await coordinator.async_simulate_cnmc()

    coordinator.cnmc_client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_simulation_rejects_first_day_without_request(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 1, 1), date(2026, 1, 1)),
    )
    _freeze_datetime(monkeypatch, month=1, day=1)

    with pytest.raises(UpdateFailed, match="complete measured calendar month"):
        await coordinator.async_simulate_cnmc()

    coordinator.cnmc_client.async_calculate_bill.assert_not_awaited()


@pytest.mark.parametrize(
    ("provider_error", "message"),
    [
        (CNMCError(), "CNMC simulation failed"),
    ],
)
async def test_cnmc_provider_errors_are_mapped_to_update_failures(
    hass: HomeAssistant,
    provider_error: Exception,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(side_effect=provider_error))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    with pytest.raises(UpdateFailed, match=message):
        await coordinator.async_simulate_cnmc()


async def test_cnmc_requires_valid_manual_autoconsumption_settings(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock())
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    with pytest.raises(
        UpdateFailed,
        match=(
            "CNMC autoconsumption requires valid PV power and installation date"
        ),
    ):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_rejects_future_pv_installation_date(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock())
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2027-01-01",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    with pytest.raises(UpdateFailed, match="cannot be in the future"):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_skips_months_without_complete_measured_history(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 29)),
    )

    with pytest.raises(UpdateFailed, match="complete measured calendar month"):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_skips_month_when_contract_does_not_cover_full_month(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        client=client,
    )
    december_contract = Contract(
        start_date=date(2026, 12, 1),
        end_date=None,
        marketer="Synthetic marketer",
        distributor_code="1234",
        contracted_power_kw=(Decimal("4.6"), Decimal("4.6")),
    )
    _set_data(
        coordinator,
        contracts=(december_contract,),
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    with pytest.raises(
        UpdateFailed, match="complete measured calendar month and contract"
    ):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_success_stores_the_estimate_and_selected_inputs(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    recorder = SimpleNamespace(async_clear_statistics=Mock())
    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=recorder,
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ) as add_statistics,
    ):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_awaited_once_with(
        "synthetic-cups",
        "28013",
        list(coordinator.data.consumption),
        date(2026, 11, 1),
        date(2026, 11, 30),
        (Decimal("4.6"), Decimal("4.6")),
        autoconsumption=False,
        autoconsumption_power_kw=None,
    )
    assert coordinator.data is not None
    assert coordinator.data.cnmc_estimate == _ESTIMATE
    assert coordinator.data.cnmc_estimates == (_ESTIMATE,)
    assert coordinator._load_cnmc_estimates() == [_ESTIMATE]
    add_statistics.assert_called_once()
    assert add_statistics.call_args.args[1]["statistic_id"].endswith("_cnmc_pvpc_total")
    assert add_statistics.call_args.args[2][0]["state"] == 12.34


async def test_cnmc_autoconsumption_uses_manual_power_and_datadis_values(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2020-01-01",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(
            date(2026, 11, 1), date(2026, 11, 30), self_consumption=True
        ),
    )

    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=SimpleNamespace(async_clear_statistics=Mock()),
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ),
    ):
        await coordinator.async_simulate_cnmc()

    assert client.async_calculate_bill.await_args.kwargs == {
        "autoconsumption": True,
        "autoconsumption_power_kw": Decimal("5.2"),
    }


async def test_cnmc_autoconsumption_skips_month_with_missing_self_consumption(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(return_value=_ESTIMATE))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "5.2",
            OPT_CNMC_PV_INSTALLATION_DATE: "2020-01-01",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )

    with pytest.raises(UpdateFailed, match="complete measured calendar month"):
        await coordinator.async_simulate_cnmc()

    client.async_calculate_bill.assert_not_awaited()


async def test_cnmc_failure_preserves_previous_monthly_estimates(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=12)
    client = SimpleNamespace(async_calculate_bill=AsyncMock(side_effect=CNMCError()))
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(date(2026, 11, 1), date(2026, 11, 30)),
    )
    assert coordinator.data is not None
    coordinator.async_set_updated_data(
        replace(
            coordinator.data,
            cnmc_estimate=_ESTIMATE,
            cnmc_estimates=(_ESTIMATE,),
        )
    )
    prior_store = {"cnmc_estimates": [coordinator._serialize_cnmc_estimate(_ESTIMATE)]}
    coordinator._stored = prior_store

    with (
        patch.object(coordinator._store, "async_save", new=AsyncMock()) as save,
        patch.object(coordinator, "_import_cnmc_statistics") as import_statistics,
        pytest.raises(UpdateFailed, match="CNMC simulation failed"),
    ):
        await coordinator.async_simulate_cnmc()

    save.assert_not_awaited()
    import_statistics.assert_not_called()
    assert coordinator.data is not None
    assert coordinator.data.cnmc_estimates == (_ESTIMATE,)
    assert coordinator._stored == prior_store


async def test_cnmc_recalculates_each_complete_month_as_a_separate_statistic(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _freeze_datetime(monkeypatch, month=3)
    january_estimate = CNMCBillEstimate(
        date(2026, 1, 1),
        date(2026, 1, 31),
        Decimal("45.00"),
        None,
        None,
        None,
        None,
    )
    february_estimate = CNMCBillEstimate(
        date(2026, 2, 1),
        date(2026, 2, 28),
        Decimal("39.00"),
        None,
        None,
        None,
        None,
    )
    client = SimpleNamespace(
        async_calculate_bill=AsyncMock(
            side_effect=[january_estimate, february_estimate]
        )
    )
    coordinator = _coordinator(
        hass,
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
            OPT_CNMC_AUTOCONSUMPTION: True,
            OPT_CNMC_PV_POWER_KW: "3.6",
            OPT_CNMC_PV_INSTALLATION_DATE: "2026-02-01",
        },
        client=client,
    )
    _set_data(
        coordinator,
        consumption=_monthly_readings(
            date(2026, 1, 1), date(2026, 2, 28), self_consumption=True
        ),
    )
    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=SimpleNamespace(async_clear_statistics=Mock()),
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ) as add_statistics,
    ):
        await coordinator.async_simulate_cnmc()

    assert client.async_calculate_bill.await_count == 2
    assert [call.args[3:5] for call in client.async_calculate_bill.await_args_list] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
    ]
    assert [
        call.kwargs["autoconsumption"]
        for call in client.async_calculate_bill.await_args_list
    ] == [False, True]
    assert [
        call.kwargs["autoconsumption_power_kw"]
        for call in client.async_calculate_bill.await_args_list
    ] == [None, Decimal("3.6")]
    assert coordinator.data is not None
    assert coordinator.data.cnmc_estimates == (
        january_estimate,
        february_estimate,
    )
    statistics = add_statistics.call_args.args[2]
    assert [item["state"] for item in statistics] == [45.0, 39.0]
    assert [item["sum"] for item in statistics] == [45.0, 84.0]


async def test_reprocessing_requires_loaded_history(hass: HomeAssistant) -> None:
    coordinator = _coordinator(hass)

    with pytest.raises(UpdateFailed, match="No electricity history"):
        await coordinator.async_reprocess_statistics()


async def test_invalid_store_and_legacy_tariff_options_are_reported(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with pytest.raises(ConfigEntryError, match="additional tariff charges"):
        _coordinator(hass, options={OPT_ADDITIONAL_CHARGES: 42})

    legacy_options = {
        LEGACY_OPT_POWER_PRICE_P1_ENTITY: "sensor.legacy_power_p1",
        LEGACY_OPT_POWER_PRICE_P2_ENTITY: "sensor.legacy_power_p2",
    }
    with caplog.at_level(
        logging.WARNING, logger="custom_components.energy_data.coordinator"
    ):
        _coordinator(hass, options=legacy_options)

    assert "Period-specific power rate options are no longer supported." in caplog.text


async def test_setup_rejects_non_object_persisted_history(hass: HomeAssistant) -> None:
    coordinator = _coordinator(hass)
    coordinator._store = SimpleNamespace(async_load=AsyncMock(return_value=[]))

    with pytest.raises(UpdateFailed, match="invalid shape"):
        await coordinator._async_setup()


async def test_statistics_import_skips_unusable_and_out_of_overlap_readings(
    hass: HomeAssistant,
) -> None:
    coordinator = _coordinator(hass)
    estimated = ConsumptionReading(
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        local_date=date(2026, 1, 1),
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="estimated",
    )
    unresolved = ConsumptionReading(
        timestamp=None,
        local_date=date(2026, 1, 2),
        local_time="02:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    older_measured = ConsumptionReading(
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        local_date=date(2026, 1, 1),
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    _set_data(coordinator, consumption=(estimated, unresolved))
    recorder = SimpleNamespace(async_clear_statistics=Mock())

    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=recorder,
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ) as add_statistics,
    ):
        coordinator._import_consumption_statistics(coordinator.data, date.min)
        _set_data(coordinator, consumption=(older_measured,))
        coordinator._import_consumption_statistics(coordinator.data, date(2026, 1, 5))

    add_statistics.assert_not_called()
    assert recorder.async_clear_statistics.call_count == 2


async def test_export_and_self_consumption_statistics_require_present_measured_values(
    hass: HomeAssistant,
) -> None:
    coordinator = _coordinator(hass)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    readings = (
        ConsumptionReading(
            timestamp=start,
            local_date=date(2026, 1, 1),
            local_time="01:00",
            consumption_kwh=Decimal("1"),
            measurement_quality="measured",
            surplus_kwh=Decimal("0.3"),
            self_consumption_kwh=Decimal("0.2"),
        ),
        ConsumptionReading(
            timestamp=start + timedelta(hours=1),
            local_date=date(2026, 1, 1),
            local_time="02:00",
            consumption_kwh=Decimal("1"),
            measurement_quality="measured",
            self_consumption_kwh=Decimal(0),
        ),
        ConsumptionReading(
            timestamp=start + timedelta(hours=2),
            local_date=date(2026, 1, 1),
            local_time="03:00",
            consumption_kwh=Decimal("1"),
            measurement_quality="estimated",
            surplus_kwh=Decimal("0.8"),
            self_consumption_kwh=Decimal("0.8"),
        ),
        ConsumptionReading(
            timestamp=None,
            local_date=date(2026, 1, 1),
            local_time=None,
            consumption_kwh=Decimal("1"),
            measurement_quality="measured",
            surplus_kwh=Decimal("0.7"),
            self_consumption_kwh=Decimal("0.7"),
        ),
    )
    _set_data(coordinator, consumption=readings)
    recorder = SimpleNamespace(async_clear_statistics=Mock())

    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=recorder,
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ) as add_statistics,
    ):
        coordinator._import_reading_statistics(coordinator.data, date.min)

    assert recorder.async_clear_statistics.call_count == 3
    statistics_by_id = {
        args[1]["statistic_id"]: args[2] for args, _ in add_statistics.call_args_list
    }
    export_statistics = statistics_by_id[f"{DOMAIN}:{coordinator.supply_id}_export"]
    self_consumption_statistics = statistics_by_id[
        f"{DOMAIN}:{coordinator.supply_id}_self_consumption"
    ]
    assert len(export_statistics) == 1
    assert export_statistics[0]["state"] == pytest.approx(0.3)
    assert export_statistics[0]["sum"] == pytest.approx(0.3)
    assert len(self_consumption_statistics) == 2
    assert self_consumption_statistics[0]["state"] == pytest.approx(0.2)
    assert self_consumption_statistics[1]["state"] == 0
    assert self_consumption_statistics[1]["sum"] == pytest.approx(0.2)


async def test_tariff_statistics_imports_complete_hourly_costs_per_profile(
    hass: HomeAssistant,
) -> None:
    """Each profile publishes stable hourly cost totals from complete days."""
    day = date(2026, 12, 1)
    start = datetime.combine(day, datetime.min.time(), tzinfo=_TIMEZONE).astimezone(UTC)
    readings = []
    for hour in range(24):
        timestamp = start + timedelta(hours=hour)
        local_time = timestamp.astimezone(_TIMEZONE)
        readings.append(
            ConsumptionReading(
                timestamp=timestamp,
                local_date=day,
                local_time=local_time.strftime("%H:%M"),
                consumption_kwh=Decimal("1"),
                measurement_quality="measured",
            )
        )
    timestamps = [int(reading.timestamp.timestamp()) for reading in readings]
    coordinator = _coordinator(
        hass,
        options={
            OPT_ENERGY_PRICE_ENTITY: "sensor.default_price",
            OPT_TARIFF_PROFILES: [
                {
                    "id": "market",
                    "name": "Market",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.market_price",
                }
            ],
        },
    )
    hourly_values = {
        entity: dict.fromkeys(timestamps, Decimal("0.10"))
        for entity in ("sensor.default_price", "sensor.market_price")
    }
    recorder = SimpleNamespace(async_clear_statistics=Mock())

    with (
        patch(
            "custom_components.energy_data.coordinator.get_instance",
            return_value=recorder,
        ),
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=AsyncMock(return_value=hourly_values),
        ),
        patch(
            "custom_components.energy_data.coordinator.async_add_external_statistics"
        ) as add_statistics,
    ):
        await coordinator._async_cost_summaries(
            readings,
            datetime(2026, 12, 2, tzinfo=_TIMEZONE),
            statistics_start=date.min,
        )

    assert add_statistics.call_count == 2
    assert recorder.async_clear_statistics.call_count == 2
    for call_args, _ in add_statistics.call_args_list:
        _, metadata, statistics = call_args
        assert metadata["statistic_id"].startswith(f"{DOMAIN}:")
        assert metadata["statistic_id"].endswith("_tariff_cost")
        assert metadata["has_sum"] is True
        assert metadata["unit_of_measurement"] == "€"
        assert len(statistics) == 24
        assert statistics[-1]["sum"] == pytest.approx(2.40)
