"""Offline tests for the observed Datadis response shapes."""

from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from custom_components.energy_data.api.datadis.client import (
    oldest_supported_month,
    parse_consumption,
    parse_contracts,
    parse_maximum_demand,
    parse_supplies,
)
from custom_components.energy_data.api.datadis.exceptions import DatadisInvalidResponse


def _supply_row(**updates: object) -> dict[str, object]:
    return {
        "cups": "ES0000000000000000AA",
        "distributorCode": "2",
        "pointType": 5,
        "validDateFrom": "",
        "validDateTo": "",
        **updates,
    }


def _consumption_row(**updates: object) -> dict[str, object]:
    return {
        "date": "2026/12/01",
        "time": "01:00",
        "consumptionKWh": 0.24,
        "obtainMethod": "Real",
        **updates,
    }


def test_parse_supply_contract_and_optional_dates() -> None:
    supplies = parse_supplies(
        {
            "supplies": [
                {
                    "cups": "ES0000000000000000AA",
                    "distributorCode": "2",
                    "pointType": 5,
                    "validDateFrom": "2024/01/01",
                    "validDateTo": "",
                }
            ]
        }
    )

    assert supplies[0].valid_from == date(2024, 1, 1)
    assert supplies[0].valid_to is None
    assert parse_contracts(
        {
            "contract": [
                {
                    "startDate": "2024/01/01",
                    "endDate": "",
                    "marketer": "Example",
                    "contractedPowerkW": [4.6, 4.6],
                }
            ]
        },
        supplies[0],
    )[0].contracted_power_kw == (Decimal("4.6"), Decimal("4.6"))


def test_missing_optional_consumption_fields_stay_missing() -> None:
    readings = parse_consumption(
        {
            "timeCurve": [
                {
                    "date": "2026/12/01",
                    "time": "01:00",
                    "consumptionKWh": 0.24,
                    "obtainMethod": "Real",
                }
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )

    assert readings[0].consumption_kwh == Decimal("0.24")
    assert readings[0].timestamp is not None
    assert readings[0].timestamp.isoformat() == "2026-12-01T00:00:00+01:00"
    assert readings[0].local_time == "00:00"
    assert readings[0].source_date == date(2026, 12, 1)
    assert readings[0].source_time == "01:00"
    assert readings[0].surplus_kwh is None
    assert readings[0].generation_kwh is None
    assert readings[0].is_real
    assert readings[0].measurement_quality == "measured"


@pytest.mark.parametrize(
    ("obtain_method", "expected_quality"),
    [("Estimated", "estimated"), ("Provider-specific", "unknown")],
)
def test_provider_quality_labels_are_normalized(
    obtain_method: str, expected_quality: str
) -> None:
    reading = parse_consumption(
        {"timeCurve": [_consumption_row(obtainMethod=obtain_method)]},
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.measurement_quality == expected_quality


def test_midnight_end_label_is_stored_as_the_previous_hour_start() -> None:
    reading = parse_consumption(
        {
            "timeCurve": [
                {
                    "date": "2026/12/03",
                    "time": "00:00",
                    "consumptionKWh": 0.24,
                    "obtainMethod": "Real",
                }
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.local_date == date(2026, 12, 3)
    assert reading.local_time == "23:00"
    assert reading.timestamp is not None
    assert reading.timestamp.isoformat() == "2026-12-03T23:00:00+01:00"
    assert reading.source_date == date(2026, 12, 3)
    assert reading.source_time == "00:00"
    assert reading.measurement_quality == "measured"


def test_web_24_label_matches_datadis_midnight_end_alias() -> None:
    reading = parse_consumption(
        {
            "timeCurve": [
                _consumption_row(date="2025/08/01", time="24:00"),
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is not None
    assert reading.timestamp.isoformat() == "2025-08-01T23:00:00+02:00"
    assert reading.local_date == date(2025, 8, 1)
    assert reading.local_time == "23:00"
    assert reading.source_time == "24:00"


def test_end_labels_form_contiguous_interval_starts_across_dates() -> None:
    readings = parse_consumption(
        {
            "timeCurve": [
                _consumption_row(date="2025/01/01", time="23:00"),
                _consumption_row(date="2025/01/01", time="00:00"),
                _consumption_row(date="2025/01/02", time="01:00"),
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )

    assert [
        reading.timestamp.isoformat()
        for reading in readings
        if reading.timestamp is not None
    ] == [
        "2025-01-01T22:00:00+01:00",
        "2025-01-01T23:00:00+01:00",
        "2025-01-02T00:00:00+01:00",
    ]


@pytest.mark.parametrize(
    ("record_date", "expected_timestamp"),
    [
        ("2026/03/29", "2026-03-29T23:00:00+02:00"),
        ("2026/10/25", "2026-10-25T23:00:00+01:00"),
    ],
)
def test_midnight_end_label_uses_local_timezone_across_dst(
    record_date: str, expected_timestamp: str
) -> None:
    reading = parse_consumption(
        {"timeCurve": [_consumption_row(date=record_date, time="00:00")]},
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is not None
    assert reading.timestamp.isoformat() == expected_timestamp


def test_duplicate_midnight_boundaries_are_rejected_as_duplicate_intervals() -> None:
    midnight_reading = {
        "date": "2026/12/03",
        "time": "00:00",
        "consumptionKWh": 0.24,
        "obtainMethod": "Real",
    }

    with pytest.raises(
        DatadisInvalidResponse, match="Duplicate Datadis consumption interval"
    ):
        parse_consumption(
            {"timeCurve": [midnight_reading, midnight_reading]},
            ZoneInfo("Europe/Madrid"),
        )


def test_ambiguous_single_fall_back_end_has_no_guessed_timestamp() -> None:
    reading = parse_consumption(
        {
            "timeCurve": [
                {
                    "date": "2026/10/25",
                    "time": "02:00",
                    "consumptionKWh": 0.5,
                    "obtainMethod": "Real",
                }
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is None
    assert reading.local_time is None
    assert reading.source_time == "02:00"


def test_spring_forward_end_label_resolves_to_real_start_instant() -> None:
    reading = parse_consumption(
        {"timeCurve": [_consumption_row(date="2025/03/30", time="03:00")]},
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is not None
    assert reading.timestamp.isoformat() == "2025-03-30T01:00:00+01:00"
    assert reading.local_time == "01:00"


def test_nonexistent_spring_forward_end_has_no_guessed_timestamp() -> None:
    reading = parse_consumption(
        {"timeCurve": [_consumption_row(date="2025/03/30", time="02:00")]},
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is None
    assert reading.local_time is None


def test_duplicate_nonexistent_spring_forward_end_labels_are_rejected() -> None:
    row = _consumption_row(date="2026/03/29", time="02:00")

    with pytest.raises(
        DatadisInvalidResponse, match="Duplicate Datadis daylight-saving interval"
    ):
        parse_consumption({"timeCurve": [row, row]}, ZoneInfo("Europe/Madrid"))


def test_two_fall_back_end_labels_keep_occurrences_without_guessed_instants() -> (
    None
):
    readings = parse_consumption(
        {
            "timeCurve": [
                {
                    "date": "2026/10/25",
                    "time": "02:00",
                    "consumptionKWh": 0.5,
                    "obtainMethod": "Real",
                },
                {
                    "date": "2026/10/25",
                    "time": "02:00",
                    "consumptionKWh": 0.7,
                    "obtainMethod": "Real",
                },
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )

    assert readings[0].timestamp is None
    assert readings[1].timestamp is None
    assert readings[0].local_time is None
    assert readings[1].local_time is None
    assert readings[0].local_occurrence == 0
    assert readings[1].local_occurrence == 1


def test_more_than_two_fall_back_end_labels_are_rejected() -> None:
    row = _consumption_row(date="2026/10/25", time="02:00")

    with pytest.raises(
        DatadisInvalidResponse, match="Duplicate Datadis daylight-saving interval"
    ):
        parse_consumption(
            {"timeCurve": [row, row, row]},
            ZoneInfo("Europe/Madrid"),
        )


def test_unambiguous_end_after_fall_back_resolves_correct_start_fold() -> None:
    reading = parse_consumption(
        {
            "timeCurve": [
                _consumption_row(date="2026/10/25", time="03:00")
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )[0]

    assert reading.timestamp is not None
    assert reading.timestamp.isoformat() == "2026-10-25T02:00:00+01:00"
    assert reading.local_time == "02:00"


def test_invalid_required_field_is_surfaced() -> None:
    with pytest.raises(DatadisInvalidResponse):
        parse_consumption(
            {
                "timeCurve": [
                    {
                        "date": "2026/12/01",
                        "time": "01:00",
                        "obtainMethod": "Real",
                    }
                ]
            },
            ZoneInfo("Europe/Madrid"),
        )


def test_maximum_demand_normalizes_value_and_period() -> None:
    result = parse_maximum_demand(
        {
            "maxPower": [
                {
                    "date": "2026/12/01",
                    "time": "14:15",
                    "maxPower": 3.2,
                    "period": "P1",
                }
            ]
        },
        ZoneInfo("Europe/Madrid"),
    )

    assert result[0].value_kw == Decimal("3.2")
    assert result[0].tariff_period == "P1"


def test_two_year_window_rounds_to_next_month_when_needed() -> None:
    assert oldest_supported_month(date(2026, 12, 4)) == date(2025, 1, 1)
    assert oldest_supported_month(date(2026, 2, 28)) == date(2024, 3, 1)
    assert oldest_supported_month(date(2026, 12, 1)) == date(2024, 12, 1)


def test_leap_day_history_limit_uses_valid_calendar_date() -> None:
    assert oldest_supported_month(date(2024, 2, 29)) == date(2022, 3, 1)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"supplies": None},
        {"supplies": [None]},
        {"supplies": [{"cups": "ES0000000000000000AA"}]},
        {"supplies": [_supply_row(distributorCode=True)]},
        {"supplies": [_supply_row(pointType=True)]},
        {"supplies": [_supply_row(validDateFrom="not-a-date")]},
    ],
)
def test_malformed_supply_records_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(DatadisInvalidResponse):
        parse_supplies(payload)


@pytest.mark.parametrize(
    "row",
    [
        {},
        {"startDate": "", "endDate": "", "marketer": "Example"},
        {
            "startDate": "",
            "endDate": "",
            "marketer": 42,
            "contractedPowerkW": [],
        },
        {
            "startDate": "",
            "endDate": "",
            "marketer": "Example",
            "contractedPowerkW": [True],
        },
        {
            "startDate": "invalid-date",
            "endDate": "",
            "marketer": "Example",
            "contractedPowerkW": [4.6],
        },
        {
            "startDate": 2026,
            "endDate": "",
            "marketer": "Example",
            "contractedPowerkW": [4.6],
        },
    ],
)
def test_malformed_contract_records_are_rejected(row: dict[str, object]) -> None:
    supply = parse_supplies({"supplies": [_supply_row()]})[0]
    with pytest.raises(DatadisInvalidResponse):
        parse_contracts({"contract": [row]}, supply)


@pytest.mark.parametrize(
    "row",
    [
        _consumption_row(time=None),
        _consumption_row(time="not-a-time"),
        _consumption_row(time="01:30"),
        _consumption_row(consumptionKWh=True),
        _consumption_row(consumptionKWh="not-a-number"),
        _consumption_row(consumptionKWh=-1),
        _consumption_row(obtainMethod=""),
        _consumption_row(surplusEnergyKWh=-0.1),
        _consumption_row(period=1),
    ],
)
def test_malformed_consumption_values_are_rejected(row: dict[str, object]) -> None:
    with pytest.raises(DatadisInvalidResponse):
        parse_consumption({"timeCurve": [row]}, ZoneInfo("Europe/Madrid"))


def test_duplicate_ordinary_consumption_intervals_are_rejected() -> None:
    row = _consumption_row()
    with pytest.raises(
        DatadisInvalidResponse, match="Duplicate Datadis consumption interval"
    ):
        parse_consumption(
            {"timeCurve": [row, row]},
            ZoneInfo("Europe/Madrid"),
        )


@pytest.mark.parametrize(
    "row",
    [
        {},
        {"date": "2026/12/01", "time": "bad-time", "maxPower": 3.2},
        {"date": "2026/12/01", "time": "14:15", "maxPower": True},
        {
            "date": "2026/12/01",
            "time": "14:15",
            "maxPower": 3.2,
            "period": 1,
        },
        {"date": "2026/12/01", "time": 14, "maxPower": 3.2},
    ],
)
def test_malformed_maximum_demand_records_are_rejected(
    row: dict[str, object],
) -> None:
    with pytest.raises(DatadisInvalidResponse):
        parse_maximum_demand({"maxPower": [row]}, ZoneInfo("Europe/Madrid"))
