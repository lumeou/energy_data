"""Tests for sanitized local live-validation output."""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

import scripts.validate_live_apis as live_validation
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    Supply,
)
from scripts.validate_live_apis import (
    _arguments,
    _remaining_datadis_delay,
    _summarize_readings,
    _write_sanitized_readings,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path


def test_summary_does_not_print_unrecognized_provider_quality_label(
    capsys: pytest.CaptureFixture[str],
) -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2026, 1, 1),
        local_time="00:00",
        consumption_kwh=Decimal("1.2"),
        obtain_method="unexpected-private-label",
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
        obtain_method="real",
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


def test_datadis_request_pacing_maintains_thirty_second_minimum() -> None:
    assert _remaining_datadis_delay(None, 100.0) == 0
    assert _remaining_datadis_delay(100.0, 110.0) == 20.0
    assert _remaining_datadis_delay(100.0, 131.0) == 0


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
                    obtain_method="provider-private-label",
                )
            ]

        async def async_get_maximum_demand(
            self, supply: Supply, start_date: date, end_date: date
        ) -> list[MaximumDemand]:
            raise AssertionError("Maximum demand must not be requested.")

    monkeypatch.setattr(live_validation, "ClientSession", fake_session)
    monkeypatch.setattr(live_validation, "DatadisClient", FakeDatadisClient)
    monkeypatch.setattr(live_validation, "DATADIS_REQUEST_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(live_validation, "getpass", lambda _prompt: next(credentials))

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
    serialized = output_path.read_text(encoding="utf-8")
    payload = json.loads(serialized)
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
