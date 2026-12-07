"""Tests for sanitized local live-validation output."""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

import scripts.validate_live_apis as live_validation
from custom_components.energy_data.api.cnmc.models import CNMCBillEstimate
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    Supply,
)
from scripts.validate_live_apis import (
    _arguments,
    _inspect_sanitized_export,
    _load_sanitized_input,
    _summarize_readings,
    _write_sanitized_readings,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path


def _sanitized_export() -> dict[str, object]:
    start = datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Madrid"))
    readings = []
    for hour in range(48):
        timestamp = start + timedelta(hours=hour)
        local_timestamp = timestamp.astimezone(ZoneInfo("Europe/Madrid"))
        readings.append(
            {
                "timestamp": local_timestamp.isoformat(),
                "local_date": local_timestamp.date().isoformat(),
                "local_time": local_timestamp.strftime("%H:%M"),
                "local_occurrence": 0,
                "source_date": None,
                "source_time": None,
                "consumption_kwh": "0.5",
                "quality": "measured",
            }
        )
    return {
        "schema_version": 3,
        "timezone": "Europe/Madrid",
        "timestamp_role": "interval_start",
        "source_time_role": "interval_end",
        "period": {"start_date": "2026-01-01", "end_date": "2026-01-02"},
        "readings": readings,
    }


def test_summary_does_not_print_unrecognized_provider_quality_label(
    capsys: pytest.CaptureFixture[str],
) -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2026, 1, 1),
        local_time="00:00",
        consumption_kwh=Decimal("1.2"),
        measurement_quality="unknown",
    )

    _summarize_readings([reading], date(2026, 1, 1), date(2026, 1, 2))

    output = capsys.readouterr().out
    assert "unexpected-private-label" not in output
    assert "'unknown': 1" in output
    assert "2026-01-01: 1 interval(s); quality={'unknown': 1}" in output
    assert "2026-01-02: 0 interval(s); quality={}" in output


def test_summary_uses_monthly_groups_for_wide_ranges(
    capsys: pytest.CaptureFixture[str],
) -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2026, 1, 1),
        local_time="00:00",
        consumption_kwh=Decimal("1.2"),
        measurement_quality="measured",
    )

    _summarize_readings(
        [reading], date(2026, 1, 1), date(2026, 3, 31)
    )

    output = capsys.readouterr().out
    assert "Monthly coverage:" in output
    assert "2026-01: 1 interval(s); quality={'measured': 1}" in output
    assert "2026-02: 0 interval(s); quality={}" in output
    assert "2026-03: 0 interval(s); quality={}" in output
    assert "Daily coverage:" not in output


def test_sanitized_input_loads_only_resolved_measured_interval_starts(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(_sanitized_export()), encoding="utf-8")

    readings, start_date, end_date = _load_sanitized_input(input_path)

    assert len(readings) == 48
    assert start_date == date(2026, 1, 1)
    assert end_date == date(2026, 1, 2)
    assert readings[0].timestamp is not None
    assert readings[0].timestamp.isoformat() == "2026-01-01T00:00:00+01:00"


def test_sanitized_export_preserves_datadis_end_label_separately(
    tmp_path: Path,
) -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2025, 8, 1, 23, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2025, 8, 1),
        local_time="23:00",
        consumption_kwh=Decimal("0.5"),
        measurement_quality="measured",
        source_date=date(2025, 8, 1),
        source_time="00:00",
    )
    export_path = tmp_path / "readings.json"

    written = _write_sanitized_readings(
        export_path, [reading], date(2025, 8, 1), date(2025, 8, 1)
    )
    payload = json.loads(export_path.read_text(encoding="utf-8"))
    restored, _, _ = _load_sanitized_input(export_path)

    assert written == 1
    assert payload["readings"][0]["local_time"] == "23:00"
    assert payload["readings"][0]["source_time"] == "00:00"
    assert restored[0].timestamp == reading.timestamp
    assert restored[0].source_date == reading.source_date
    assert restored[0].source_time == reading.source_time


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("timestamp_role", "interval_end"),
        ("timezone", "UTC"),
        ("source_time_role", "interval_start"),
    ],
)
def test_sanitized_input_rejects_unsupported_metadata(
    tmp_path: Path, field: str, value: str
) -> None:
    payload = _sanitized_export()
    payload[field] = value
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="supported interval-start"):
        _load_sanitized_input(input_path)


def test_sanitized_input_rejects_timestamp_not_matching_local_start(
    tmp_path: Path,
) -> None:
    payload = _sanitized_export()
    rows = payload["readings"]
    assert isinstance(rows, list)
    first_row = rows[0]
    assert isinstance(first_row, dict)
    first_row["timestamp"] = "2026-01-01T01:00:00+01:00"
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="must match its local date and time"):
        _load_sanitized_input(input_path)


def test_offline_inspection_reports_quality_without_network_requests(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    payload = _sanitized_export()
    rows = payload["readings"]
    assert isinstance(rows, list)
    first_row = rows[0]
    assert isinstance(first_row, dict)
    first_row["quality"] = "unknown"
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["validate_live_apis", "--inspect-sanitized", str(input_path)],
    )

    def reject_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Offline inspection must not create a network client.")

    monkeypatch.setattr(live_validation, "ClientSession", reject_network)
    monkeypatch.setattr(live_validation, "DatadisClient", reject_network)
    monkeypatch.setattr(live_validation, "CNMCClient", reject_network)

    live_validation.main()

    output = capsys.readouterr().out
    assert "no network requests were made" in output
    assert "'unknown': 1" in output
    assert "48/48 expected starts present" in output
    assert "CNMC readiness: not ready (1 reading(s) are not measured)." in output


def test_offline_inspection_reports_missing_and_duplicate_intervals(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    payload = _sanitized_export()
    rows = payload["readings"]
    assert isinstance(rows, list)
    rows.pop(5)
    first_row = rows[0]
    assert isinstance(first_row, dict)
    rows.append(first_row.copy())
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    _inspect_sanitized_export(input_path)

    output = capsys.readouterr().out
    assert "47/48 expected starts present" in output
    assert "missing=1; duplicates=1" in output
    assert "CNMC readiness: not ready" in output


def test_offline_inspection_uses_23_hour_local_day_coverage(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    timezone = ZoneInfo("Europe/Madrid")
    first_utc_start = datetime(2025, 3, 29, 23, tzinfo=ZoneInfo("UTC"))
    readings = []
    for hour in range(23):
        local_timestamp = (
            first_utc_start + timedelta(hours=hour)
        ).astimezone(timezone)
        readings.append(
            {
                "timestamp": local_timestamp.isoformat(),
                "local_date": local_timestamp.date().isoformat(),
                "local_time": local_timestamp.strftime("%H:%M"),
                "local_occurrence": 0,
                "source_date": None,
                "source_time": None,
                "consumption_kwh": "0.5",
                "quality": "measured",
            }
        )
    payload = {
        "schema_version": 3,
        "timezone": "Europe/Madrid",
        "timestamp_role": "interval_start",
        "source_time_role": "interval_end",
        "period": {"start_date": "2025-03-30", "end_date": "2025-03-30"},
        "readings": readings,
    }
    input_path = tmp_path / "dst-readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    _inspect_sanitized_export(input_path)

    output = capsys.readouterr().out
    assert "2025-03-30: 23/23 expected" in output
    assert "CNMC readiness: ready" in output


def test_offline_inspection_rejects_inconsistent_source_end_label(
    tmp_path: Path,
) -> None:
    payload = _sanitized_export()
    rows = payload["readings"]
    assert isinstance(rows, list)
    first_row = rows[0]
    assert isinstance(first_row, dict)
    first_row["source_date"] = "2026-01-01"
    first_row["source_time"] = "02:00"
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="source end label"):
        _inspect_sanitized_export(input_path)


def test_sanitized_input_rejects_estimated_readings(tmp_path: Path) -> None:
    payload = _sanitized_export()
    rows = payload["readings"]
    assert isinstance(rows, list)
    first_row = rows[0]
    assert isinstance(first_row, dict)
    first_row["quality"] = "estimated"
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="only measured, resolved"):
        _load_sanitized_input(input_path)


def test_sanitized_input_requires_explicit_cnmc_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_live_apis",
            "--sanitized-input",
            "readings.json",
        ],
    )

    with pytest.raises(SystemExit) as error:
        _arguments()

    assert error.value.code == 2


def test_sanitized_input_accepts_multiweek_period_without_datadis_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_live_apis",
            "--sanitized-input",
            "readings.json",
            "--send-cnmc",
        ],
    )

    args = _arguments()

    assert args.sanitized_input.name == "readings.json"
    assert args.send_cnmc is True
    assert args.start_date is None


def test_sanitized_cnmc_path_never_constructs_datadis_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "readings.json"
    input_path.write_text(json.dumps(_sanitized_export()), encoding="utf-8")
    session = object()
    submitted: list[tuple[object, ...]] = []
    credentials = iter(
        ("private-cups", "12345", "4.6", "4.6", "SUBMIT-CNMC")
    )

    @asynccontextmanager
    async def fake_session() -> AsyncIterator[object]:
        yield session

    class UnexpectedDatadisClient:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("Sanitized input mode must not contact Datadis.")

    class FakeCNMCClient:
        def __init__(self, client_session: object, _timezone: object) -> None:
            assert client_session is session

        async def async_calculate_bill(
            self,
            cups: str,
            postal_code: str,
            readings: list[ConsumptionReading],
            start_date: date,
            end_date: date,
            power_periods_kw: tuple[Decimal, Decimal],
        ) -> CNMCBillEstimate:
            submitted.append(
                (
                    cups,
                    postal_code,
                    len(readings),
                    start_date,
                    end_date,
                    power_periods_kw,
                )
            )
            return CNMCBillEstimate(
                start_date=start_date,
                end_date=end_date,
                total_eur=Decimal("10"),
                energy_eur=Decimal("6"),
                power_eur=Decimal("4"),
                rent_eur=None,
                tax_eur=None,
            )

    monkeypatch.setattr(live_validation, "ClientSession", fake_session)
    monkeypatch.setattr(live_validation, "DatadisClient", UnexpectedDatadisClient)
    monkeypatch.setattr(live_validation, "CNMCClient", FakeCNMCClient)
    monkeypatch.setattr(live_validation, "getpass", lambda _prompt: next(credentials))

    asyncio.run(live_validation._async_run_sanitized_cnmc(input_path))

    assert submitted == [
        (
            "private-cups",
            "12345",
            48,
            date(2026, 1, 1),
            date(2026, 1, 2),
            (Decimal("4.6"), Decimal("4.6")),
        )
    ]


def test_consumption_only_requires_explicit_month_scoped_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_live_apis",
            "--consumption-only",
            "--start-date",
            "2026-11-03",
            "--end-date",
            "2026-11-04",
        ],
    )

    args = _arguments()

    assert args.consumption_only is True
    assert args.start_date == date(2026, 11, 3)
    assert args.end_date == date(2026, 11, 4)


def test_consumption_only_accepts_a_multi_month_history_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_live_apis",
            "--consumption-only",
            "--start-date",
            "2025-01-01",
            "--end-date",
            "2026-12-04",
        ],
    )

    args = _arguments()

    assert args.consumption_only is True
    assert args.start_date == date(2025, 1, 1)
    assert args.end_date == date(2026, 12, 4)


def test_consumption_only_skips_contract_and_maximum_demand_requests(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    requests: list[str] = []
    sleep_calls: list[float] = []
    credentials = iter(("username", "password", "private-cups"))
    output_path = tmp_path / "readings.json"

    @asynccontextmanager
    async def fake_session() -> AsyncIterator[object]:
        yield object()

    class FakeDatadisClient:
        def __init__(
            self,
            session: object,
            username: str,
            password: str,
            time_zone: ZoneInfo,
        ) -> None:
            pass

        async def async_authenticate(self) -> None:
            requests.append("authenticate")

        async def async_get_supplies(self) -> list[Supply]:
            requests.append("supplies")
            return [Supply("private-cups", "1", 1)]

        async def async_get_contracts(self, supply: Supply) -> list[Contract]:
            raise AssertionError("Contracts must not be requested.")

        async def async_get_consumption(
            self, supply: Supply, start_date: date, end_date: date
        ) -> list[ConsumptionReading]:
            requests.append("consumption")
            return [
                ConsumptionReading(
                    timestamp=None,
                    local_date=date(2026, 11, 3),
                    local_time="00:00",
                    consumption_kwh=Decimal("1.2"),
                    measurement_quality="unknown",
                )
            ]

        async def async_get_maximum_demand(
            self, supply: Supply, start_date: date, end_date: date
        ) -> list[MaximumDemand]:
            raise AssertionError("Maximum demand must not be requested.")

    monkeypatch.setattr(live_validation, "ClientSession", fake_session)
    monkeypatch.setattr(live_validation, "DatadisClient", FakeDatadisClient)
    monkeypatch.setattr(live_validation, "getpass", lambda _prompt: next(credentials))

    async def record_sleep(delay: float, _result: object = None) -> None:
        sleep_calls.append(delay)

    monkeypatch.setattr(live_validation.asyncio, "sleep", record_sleep)

    asyncio.run(
        live_validation._async_run(
            send_cnmc=False,
            consumption_only=True,
            requested_start_date=date(2026, 11, 3),
            requested_end_date=date(2026, 11, 4),
            sanitized_output=output_path,
        )
    )

    assert requests == ["authenticate", "supplies", "consumption"]
    assert sleep_calls == []
    serialized = output_path.read_text(encoding="utf-8")
    payload = json.loads(serialized)
    assert payload["schema_version"] == 3
    assert payload["timestamp_role"] == "interval_start"
    assert payload["source_time_role"] == "interval_end"
    assert payload["readings"][0]["consumption_kwh"] == "1.2"
    assert payload["readings"][0]["quality"] == "unresolved_time"
    for private_value in (
        "username",
        "password",
        "private-cups",
        "provider-private-label",
        "obtain_method",
    ):
        assert private_value not in serialized


def test_sanitized_export_does_not_overwrite_existing_file(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "existing.json"
    output_path.write_text("keep this file", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists"):
        _write_sanitized_readings(
            output_path, [], date(2026, 11, 3), date(2026, 11, 4)
        )

    assert output_path.read_text(encoding="utf-8") == "keep this file"


def test_existing_export_target_is_rejected_before_live_requests(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "existing.json"
    output_path.write_text("keep this file", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists"):
        asyncio.run(
            live_validation._async_run(
                send_cnmc=False,
                consumption_only=True,
                requested_start_date=date(2026, 11, 3),
                requested_end_date=date(2026, 11, 4),
                sanitized_output=output_path,
            )
        )

    assert output_path.read_text(encoding="utf-8") == "keep this file"


def test_arguments_reject_dates_from_different_months(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_live_apis",
            "--start-date",
            "2026-11-30",
            "--end-date",
            "2026-12-01",
        ],
    )

    with pytest.raises(SystemExit) as error:
        _arguments()

    assert error.value.code == 2
    assert "require --consumption-only" in capsys.readouterr().err
