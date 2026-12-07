"""Run an explicitly initiated, sanitized Datadis/CNMC live validation."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from getpass import getpass
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from aiohttp import ClientSession

from custom_components.energy_data.api.cnmc.client import (
    CNMCClient,
    build_consumption_csv,
)
from custom_components.energy_data.api.cnmc.exceptions import CNMCError
from custom_components.energy_data.api.datadis.client import DatadisClient
from custom_components.energy_data.api.datadis.exceptions import DatadisError
from custom_components.energy_data.local_time import (
    resolve_interval_start_from_end_label,
)
from custom_components.energy_data.models import (
    ConsumptionReading,
    MeasurementQuality,
)

if TYPE_CHECKING:
    from custom_components.energy_data.models import Supply

TIME_ZONE = ZoneInfo("Europe/Madrid")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate Datadis locally or submit an explicitly selected "
            "sanitized export to CNMC, or inspect an export offline. Datadis "
            "data is not saved unless --save-sanitized is provided."
        )
    )
    parser.add_argument(
        "--send-cnmc",
        action="store_true",
        help=(
            "Send measured consumption to the external CNMC simulator after "
            "a local confirmation prompt; with --sanitized-input, skip Datadis."
        ),
    )
    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        help=(
            "First local date to inspect; use with --end-date. Multi-month "
            "ranges require --consumption-only."
        ),
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help=(
            "Last local date to inspect; use with --start-date. Multi-month "
            "ranges require --consumption-only."
        ),
    )
    parser.add_argument(
        "--consumption-only",
        action="store_true",
        help=(
            "Skip contract and maximum-demand requests; requires an explicit "
            "date range and cannot be combined with --send-cnmc."
        ),
    )
    parser.add_argument(
        "--save-sanitized",
        type=Path,
        metavar="PATH",
        help=(
            "Write normalized readings for the selected dates to a new local "
            "JSON file; never overwrites an existing file."
        ),
    )
    parser.add_argument(
        "--sanitized-input",
        type=Path,
        metavar="PATH",
        help=(
            "Submit a schema-v3 export to the CNMC simulator without making "
            "Datadis requests; requires --send-cnmc."
        ),
    )
    parser.add_argument(
        "--inspect-sanitized",
        type=Path,
        metavar="PATH",
        help=(
            "Inspect a schema-v3 export offline; no Datadis or CNMC requests "
            "are made."
        ),
    )
    args = parser.parse_args()
    if (args.start_date is None) != (args.end_date is None):
        parser.error("--start-date and --end-date must be provided together.")
    if args.start_date is not None and args.start_date > args.end_date:
        parser.error("--start-date must not be later than --end-date.")
    if args.consumption_only:
        if args.start_date is None:
            parser.error("--consumption-only requires an explicit date range.")
        if args.send_cnmc:
            parser.error("--consumption-only cannot be combined with --send-cnmc.")
    if args.inspect_sanitized is not None and (
        args.send_cnmc
        or args.start_date is not None
        or args.end_date is not None
        or args.consumption_only
        or args.save_sanitized is not None
        or args.sanitized_input is not None
    ):
        parser.error(
            "--inspect-sanitized cannot be combined with other validation options."
        )
    if args.sanitized_input is not None:
        if not args.send_cnmc:
            parser.error("--sanitized-input requires --send-cnmc.")
        if args.start_date is not None or args.end_date is not None:
            parser.error("--sanitized-input uses the dates stored in the export.")
        if args.consumption_only or args.save_sanitized is not None:
            parser.error(
                "--sanitized-input cannot be combined with "
                "--consumption-only or --save-sanitized."
            )
    elif (
        not args.consumption_only
        and args.start_date is not None
        and (
            (args.start_date.year, args.start_date.month)
            != (args.end_date.year, args.end_date.month)
        )
    ):
        parser.error("Multi-month date ranges require --consumption-only.")
    if (
        args.send_cnmc
        and args.sanitized_input is None
        and args.start_date is not None
        and (args.end_date - args.start_date).days != 1
    ):
        parser.error("--send-cnmc requires exactly two consecutive dates.")
    return args


def _load_sanitized_export(
    path: Path,
) -> tuple[list[ConsumptionReading], date, date]:
    """Load and structurally validate a schema-3 normalized export."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Unable to read the sanitized input file.") from None
    if not isinstance(payload, dict) or payload.get("timezone") != "Europe/Madrid":
        raise ValueError("The input is not a supported interval-start export.")
    if (
        payload.get("schema_version") != 3
        or payload.get("timestamp_role") != "interval_start"
        or payload.get("source_time_role") != "interval_end"
    ):
        raise ValueError("The input is not a supported interval-start export.")

    period = payload.get("period")
    if not isinstance(period, dict):
        raise ValueError("The sanitized input period is invalid.")
    raw_start = period.get("start_date")
    raw_end = period.get("end_date")
    if not isinstance(raw_start, str) or not isinstance(raw_end, str):
        raise ValueError("The sanitized input period is invalid.")
    try:
        start_date = date.fromisoformat(raw_start)
        end_date = date.fromisoformat(raw_end)
    except ValueError:
        raise ValueError("The sanitized input period is invalid.") from None
    if (
        start_date.isoformat() != raw_start
        or end_date.isoformat() != raw_end
        or start_date > end_date
    ):
        raise ValueError("The sanitized input period is invalid.")

    raw_readings = payload.get("readings")
    if not isinstance(raw_readings, list):
        raise ValueError("The sanitized input readings are invalid.")
    readings: list[ConsumptionReading] = []
    for row in raw_readings:
        if not isinstance(row, dict):
            raise ValueError("The sanitized input contains an invalid reading.")
        raw_date = row.get("local_date")
        raw_time = row.get("local_time")
        raw_timestamp = row.get("timestamp")
        raw_consumption = row.get("consumption_kwh")
        raw_quality = row.get("quality")
        occurrence = row.get("local_occurrence")
        if (
            not isinstance(raw_date, str)
            or raw_quality
            not in ("measured", "estimated", "unknown", "unresolved_time")
            or isinstance(occurrence, bool)
            or not isinstance(occurrence, int)
            or occurrence < 0
            or isinstance(raw_consumption, bool)
            or raw_consumption is None
        ):
            raise ValueError("The sanitized input contains an invalid reading.")
        try:
            local_date = date.fromisoformat(raw_date)
            consumption = Decimal(str(raw_consumption))
        except (ValueError, InvalidOperation):
            raise ValueError(
                "The sanitized input contains an invalid reading."
            ) from None
        if (
            local_date.isoformat() != raw_date
            or not consumption.is_finite()
            or consumption < 0
        ):
            raise ValueError("The sanitized input contains an invalid reading.")

        if raw_timestamp is None:
            if raw_quality != "unresolved_time" or raw_time is not None:
                raise ValueError("The sanitized input contains an invalid reading.")
            timestamp = None
            local_time = None
            local_timestamp = None
        elif isinstance(raw_timestamp, str) and isinstance(raw_time, str):
            try:
                timestamp = datetime.fromisoformat(raw_timestamp)
            except ValueError:
                raise ValueError(
                    "The sanitized input contains an invalid reading."
                ) from None
            if (
                timestamp.tzinfo is None
                or timestamp.utcoffset() is None
                or raw_quality == "unresolved_time"
            ):
                raise ValueError("The sanitized input contains an invalid reading.")
            local_timestamp = timestamp.astimezone(TIME_ZONE)
            local_time = raw_time
            if (
                local_timestamp.date() != local_date
                or local_timestamp.strftime("%H:%M") != local_time
                or local_timestamp.minute != 0
                or local_timestamp.second != 0
                or local_timestamp.microsecond != 0
            ):
                raise ValueError(
                    "Each timestamp must match its local date and time "
                    "in Europe/Madrid."
                )
        else:
            raise ValueError("The sanitized input contains an invalid reading.")

        raw_source_date = row.get("source_date")
        raw_source_time = row.get("source_time")
        if raw_source_date is None and raw_source_time is None:
            source_date = None
            source_time = None
        elif isinstance(raw_source_date, str) and isinstance(raw_source_time, str):
            try:
                source_date = date.fromisoformat(raw_source_date)
                if source_date.isoformat() != raw_source_date:
                    raise ValueError
                source_start, ambiguous_end = (
                    resolve_interval_start_from_end_label(
                        source_date, raw_source_time, TIME_ZONE
                    )
                )
            except ValueError:
                raise ValueError(
                    "The sanitized input contains an invalid source label."
                ) from None
            if (
                (
                    local_timestamp is not None
                    and (ambiguous_end or source_start != local_timestamp)
                )
                or (
                    local_timestamp is None
                    and (source_start is not None or local_date != source_date)
                )
            ):
                raise ValueError(
                    "The source end label does not match the normalized start."
                )
            source_time = raw_source_time
        else:
            raise ValueError(
                "The sanitized input contains an invalid source label."
            )

        if not start_date <= local_date <= end_date:
            raise ValueError("The sanitized input contains an invalid reading.")
        measurement_quality: MeasurementQuality
        match raw_quality:
            case "unresolved_time":
                measurement_quality = "unknown"
            case "measured":
                measurement_quality = "measured"
            case "estimated":
                measurement_quality = "estimated"
            case "unknown":
                measurement_quality = "unknown"
            case _:
                raise ValueError("The sanitized input contains an invalid reading.")
        readings.append(
            ConsumptionReading(
                timestamp=local_timestamp,
                local_date=local_date,
                local_time=local_time,
                consumption_kwh=consumption,
                measurement_quality=measurement_quality,
                local_occurrence=occurrence,
                source_date=source_date,
                source_time=source_time,
            )
        )
    return readings, start_date, end_date


def _load_sanitized_input(
    path: Path,
) -> tuple[list[ConsumptionReading], date, date]:
    """Load an export that is suitable for the CNMC measured curve."""
    readings, start_date, end_date = _load_sanitized_export(path)
    if any(
        reading.timestamp is None
        or reading.measurement_quality != "measured"
        or reading.local_occurrence != 0
        for reading in readings
    ):
        raise ValueError(
            "CNMC input must contain only measured, resolved hourly readings."
        )
    return readings, start_date, end_date


def _expected_hourly_starts(day: date) -> set[datetime]:
    """Build the expected UTC interval starts for one local day."""
    local_start = datetime.combine(day, time.min, TIME_ZONE).astimezone(UTC)
    local_end = datetime.combine(
        day + timedelta(days=1), time.min, TIME_ZONE
    ).astimezone(UTC)
    starts: set[datetime] = set()
    current = local_start
    while current < local_end:
        starts.add(current)
        current += timedelta(hours=1)
    return starts


def _inspect_sanitized_export(path: Path) -> None:
    """Report export integrity and CNMC readiness without network access."""
    readings, start_date, end_date = _load_sanitized_export(path)
    expected_by_day: dict[date, set[datetime]] = {}
    actual_by_day: dict[date, Counter[datetime]] = {}
    unresolved_by_day: Counter[date] = Counter()
    quality_by_day: dict[date, Counter[str]] = {}

    for offset in range((end_date - start_date).days + 1):
        day = start_date + timedelta(days=offset)
        expected_by_day[day] = _expected_hourly_starts(day)
        actual_by_day[day] = Counter()
        quality_by_day[day] = Counter()

    for reading in readings:
        quality_by_day[reading.local_date][reading.quality] += 1
        if reading.timestamp is None:
            unresolved_by_day[reading.local_date] += 1
        else:
            actual_by_day[reading.local_date][
                reading.timestamp.astimezone(UTC)
            ] += 1

    daily: dict[date, dict[str, int]] = {}
    for day, expected in expected_by_day.items():
        actual = actual_by_day[day]
        unique_actual = set(actual)
        daily[day] = {
            "expected": len(expected),
            "present": len(expected & unique_actual),
            "missing": len(expected - unique_actual),
            "duplicates": sum(count - 1 for count in actual.values()),
            "unexpected": len(unique_actual - expected),
            "unresolved": unresolved_by_day[day],
        }

    totals = {
        key: sum(values[key] for values in daily.values())
        for key in (
            "expected",
            "present",
            "missing",
            "duplicates",
            "unexpected",
            "unresolved",
        )
    }
    quality = Counter(reading.quality for reading in readings)
    non_measured = sum(
        reading.measurement_quality != "measured" for reading in readings
    )
    nonzero_occurrences = sum(reading.local_occurrence != 0 for reading in readings)
    source_labels = sum(
        reading.source_date is not None and reading.source_time is not None
        for reading in readings
    )
    coverage_complete = (
        totals["missing"] == 0
        and totals["duplicates"] == 0
        and totals["unexpected"] == 0
        and totals["unresolved"] == 0
    )
    cnmc_ready = (
        bool(readings)
        and coverage_complete
        and non_measured == 0
        and nonzero_occurrences == 0
    )

    print("Offline sanitized export inspection; no network requests were made.")
    print("Schema: 3 (interval_start; source labels are interval_end)")
    print(
        f"Period: {start_date.isoformat()} through {end_date.isoformat()}"
    )
    print(f"Readings: {len(readings)}; quality: {dict(quality)}")
    print(f"Source end labels present: {source_labels}/{len(readings)}")
    print(
        "Hourly coverage: "
        f"{totals['present']}/{totals['expected']} expected starts present; "
        f"missing={totals['missing']}; duplicates={totals['duplicates']}; "
        f"unexpected={totals['unexpected']}; unresolved={totals['unresolved']}"
    )

    if end_date - start_date <= timedelta(days=31):
        print("Daily coverage:")
        for day, result in daily.items():
            print(
                f"  {day.isoformat()}: {result['present']}/{result['expected']} "
                f"expected; missing={result['missing']}; "
                f"duplicates={result['duplicates']}; "
                f"unresolved={result['unresolved']}; "
                f"quality={dict(quality_by_day[day])}"
            )
    else:
        print("Monthly coverage:")
        month = start_date.replace(day=1)
        while month <= end_date:
            days = [
                day
                for day in daily
                if (day.year, day.month) == (month.year, month.month)
            ]
            monthly = {
                key: sum(daily[day][key] for day in days)
                for key in (
                    "expected",
                    "present",
                    "missing",
                    "duplicates",
                    "unresolved",
                )
            }
            print(
                f"  {month:%Y-%m}: {monthly['present']}/{monthly['expected']} "
                f"expected; missing={monthly['missing']}; "
                f"duplicates={monthly['duplicates']}; "
                f"unresolved={monthly['unresolved']}"
            )
            month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)

    if cnmc_ready:
        print("CNMC readiness: ready (data are measured and coverage is complete).")
    else:
        reasons = []
        if not readings:
            reasons.append("no readings")
        if not coverage_complete:
            reasons.append(
                "coverage has gaps, duplicates, unexpected, or unresolved intervals"
            )
        if non_measured:
            reasons.append(f"{non_measured} reading(s) are not measured")
        if nonzero_occurrences:
            reasons.append(f"{nonzero_occurrences} nonzero local occurrence(s)")
        print(f"CNMC readiness: not ready ({'; '.join(reasons)}).")


def _prompt_cnmc_power_periods() -> tuple[Decimal, Decimal]:
    """Read two contracted power values without echoing them to the terminal."""
    values: list[Decimal] = []
    for period in (1, 2):
        raw_value = getpass(
            f"Contracted power period {period} in kW (input is hidden): "
        ).strip()
        try:
            value = Decimal(raw_value)
        except InvalidOperation:
            raise ValueError(
                "Contracted powers must be positive finite numbers."
            ) from None
        if not value.is_finite() or value <= 0:
            raise ValueError("Contracted powers must be positive finite numbers.")
        values.append(value)
    return values[0], values[1]


async def _async_run_sanitized_cnmc(input_path: Path) -> None:
    """Submit a locally saved curve without making any Datadis requests."""
    readings, start_date, end_date = _load_sanitized_input(input_path)
    _summarize_readings(readings, start_date, end_date)
    cups = getpass("CUPS to send to CNMC (input is hidden): ").strip()
    postal_code = getpass("Postal code for CNMC (input is hidden): ").strip()
    if len(postal_code) != 5 or not postal_code.isdigit():
        raise ValueError("A five-digit postal code is required for CNMC.")
    power_periods = _prompt_cnmc_power_periods()
    async with ClientSession() as session:
        await _submit_cnmc(
            session,
            cups,
            postal_code,
            readings,
            start_date,
            end_date,
            power_periods,
        )


async def _submit_cnmc(
    session: ClientSession,
    cups: str,
    postal_code: str,
    readings: list[ConsumptionReading],
    start_date: date,
    end_date: date,
    power_periods: tuple[Decimal, Decimal],
) -> None:
    """Validate, locally confirm and submit one measured consumption curve."""
    build_consumption_csv(cups, readings, start_date, end_date, TIME_ZONE)
    print(
        "CNMC will receive this supply's CUPS, postal code, contracted "
        "powers and measured hourly consumption for the dates above."
    )
    if getpass("Type SUBMIT-CNMC to transmit the real curve: ") != "SUBMIT-CNMC":
        print("CNMC request cancelled; no curve was sent.")
        return

    cnmc = CNMCClient(session, TIME_ZONE)
    estimate = await cnmc.async_calculate_bill(
        cups,
        postal_code,
        readings,
        start_date,
        end_date,
        power_periods,
    )
    print("CNMC simulation succeeded.")
    print(f"Total estimate (EUR): {estimate.total_eur}")
    print(f"Energy component (EUR): {estimate.energy_eur}")
    print(f"Power component (EUR): {estimate.power_eur}")


def _select_supply(supplies: list[Supply]) -> Supply:
    print(f"Datadis returned {len(supplies)} supply/supplies.")
    cups = getpass("Enter the CUPS to inspect (input is hidden): ").strip()
    selected = next(
        (supply for supply in supplies if supply.cups.casefold() == cups.casefold()),
        None,
    )
    if selected is None:
        raise ValueError("The entered CUPS was not returned by Datadis.")
    return selected


def _summarize_readings(
    readings: list[ConsumptionReading], start_date: date, end_date: date
) -> None:
    selected = _readings_in_period(readings, start_date, end_date)
    quality = Counter(reading.quality for reading in selected)
    unresolved = sum(reading.timestamp is None for reading in selected)
    print(f"Readings in selected period: {len(selected)}")
    print(f"Reading quality: {dict(quality)}")
    print(f"Intervals with unresolved local time: {unresolved}")
    if end_date - start_date <= timedelta(days=31):
        print("Daily coverage:")
        for day_offset in range((end_date - start_date).days + 1):
            day = start_date + timedelta(days=day_offset)
            day_readings = [
                reading for reading in selected if reading.local_date == day
            ]
            print(
                f"  {day.isoformat()}: {len(day_readings)} interval(s); "
                f"quality={dict(Counter(reading.quality for reading in day_readings))}"
            )
        return

    print("Monthly coverage:")
    month = start_date.replace(day=1)
    while month <= end_date:
        month_readings = [
            reading
            for reading in selected
            if (reading.local_date.year, reading.local_date.month)
            == (month.year, month.month)
        ]
        print(
            f"  {month:%Y-%m}: {len(month_readings)} interval(s); "
            f"quality={dict(Counter(reading.quality for reading in month_readings))}"
        )
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def _readings_in_period(
    readings: list[ConsumptionReading], start_date: date, end_date: date
) -> list[ConsumptionReading]:
    return [
        reading
        for reading in readings
        if start_date <= reading.local_date <= end_date
    ]


def _write_sanitized_readings(
    path: Path,
    readings: list[ConsumptionReading],
    start_date: date,
    end_date: date,
) -> int:
    selected = _readings_in_period(readings, start_date, end_date)
    payload = {
        "schema_version": 3,
        "timezone": "Europe/Madrid",
        "timestamp_role": "interval_start",
        "source_time_role": "interval_end",
        "period": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "readings": [
            {
                "timestamp": (
                    reading.timestamp.isoformat()
                    if reading.timestamp is not None
                    else None
                ),
                "local_date": reading.local_date.isoformat(),
                "local_time": reading.local_time,
                "source_date": (
                    reading.source_date.isoformat()
                    if reading.source_date is not None
                    else None
                ),
                "source_time": reading.source_time,
                "local_occurrence": reading.local_occurrence,
                "consumption_kwh": str(reading.consumption_kwh),
                "quality": reading.quality,
                "surplus_kwh": (
                    str(reading.surplus_kwh)
                    if reading.surplus_kwh is not None
                    else None
                ),
                "generation_kwh": (
                    str(reading.generation_kwh)
                    if reading.generation_kwh is not None
                    else None
                ),
                "self_consumption_kwh": (
                    str(reading.self_consumption_kwh)
                    if reading.self_consumption_kwh is not None
                    else None
                ),
            }
            for reading in selected
        ],
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
    try:
        with path.open("x", encoding="utf-8") as output_file:
            output_file.write(serialized)
    except FileExistsError as err:
        raise ValueError(
            "Sanitized export already exists; choose a different output path."
        ) from err
    except OSError as err:
        raise ValueError(
            "Could not write sanitized export; check the path and permissions."
        ) from err
    return len(selected)


def _validate_sanitized_output_path(path: Path) -> None:
    if path.exists():
        raise ValueError(
            "Sanitized export already exists; choose a different output path."
        )
    if not path.parent.is_dir():
        raise ValueError(
            "Sanitized export directory does not exist; choose an existing directory."
        )


async def _async_run(
    send_cnmc: bool,
    consumption_only: bool,
    requested_start_date: date | None,
    requested_end_date: date | None,
    sanitized_output: Path | None = None,
) -> None:
    if sanitized_output is not None:
        _validate_sanitized_output_path(sanitized_output)

    username = getpass("Datadis username (input is hidden): ").strip()
    password = getpass("Datadis password (input is hidden): ")
    if not username or not password:
        raise ValueError("Datadis username and password are required.")

    async with ClientSession() as session:
        datadis = DatadisClient(session, username, password, TIME_ZONE)
        await datadis.async_authenticate()
        supplies = await datadis.async_get_supplies()
        if not supplies:
            print("Datadis authentication succeeded; no supplies were returned.")
            return

        supply = _select_supply(supplies)
        today = datetime.now(TIME_ZONE).date()
        if requested_start_date is None and requested_end_date is None:
            start_date = today - timedelta(days=2)
            end_date = today - timedelta(days=1)
        elif requested_start_date is None or requested_end_date is None:
            raise ValueError("Both validation dates are required.")
        else:
            start_date = requested_start_date
            end_date = requested_end_date
        print(
            "Inspecting local dates: "
            f"{start_date.isoformat()} through {end_date.isoformat()}."
        )
        if requested_start_date is not None:
            print(
                "Datadis consumption request boundaries use month precision; "
                "the selected dates define the requested span and summary."
            )

        if not consumption_only:
            print("Requesting Datadis contract records.")
            contracts = await datadis.async_get_contracts(supply)
            active_contracts = [
                contract
                for contract in contracts
                if (contract.start_date is None or contract.start_date <= today)
                and (contract.end_date is None or contract.end_date >= today)
            ]
            print(f"Contract records returned: {len(contracts)}")
            print(
                "Active contract power periods (kW): "
                + (
                    ", ".join(
                        str(value)
                        for value in active_contracts[0].contracted_power_kw
                    )
                    if active_contracts
                    else "not available"
                )
            )
        print("Requesting Datadis consumption readings.")
        readings = await datadis.async_get_consumption(
            supply, start_date, end_date
        )
        _summarize_readings(readings, start_date, end_date)
        if sanitized_output is not None:
            exported_count = _write_sanitized_readings(
                sanitized_output, readings, start_date, end_date
            )
            print(
                "Saved "
                f"{exported_count} sanitized normalized reading(s) to the "
                "requested file."
            )

        if not consumption_only:
            print("Requesting Datadis maximum-demand records.")
            maximum_demand = await datadis.async_get_maximum_demand(
                supply, start_date, end_date
            )
            print(f"Maximum-demand records returned: {len(maximum_demand)}")

        if consumption_only:
            print(
                "Consumption-only validation complete; contract and "
                "maximum-demand endpoints were not called."
            )
            return

        if not send_cnmc:
            print("CNMC was not called. Re-run with --send-cnmc only if desired.")
            return

        if not active_contracts or len(active_contracts[0].contracted_power_kw) < 2:
            raise ValueError(
                "CNMC validation requires two contracted-power periods."
            )
        postal_code = getpass("Postal code for CNMC (input is hidden): ").strip()
        if len(postal_code) != 5 or not postal_code.isdigit():
            raise ValueError("A five-digit postal code is required for CNMC.")
        await _submit_cnmc(
            session,
            supply.cups,
            postal_code,
            readings,
            start_date,
            end_date,
            (
                active_contracts[0].contracted_power_kw[0],
                active_contracts[0].contracted_power_kw[1],
            ),
        )


def main() -> None:
    """Run the local validation and report only sanitized errors."""
    args = _arguments()
    try:
        if args.inspect_sanitized is not None:
            _inspect_sanitized_export(args.inspect_sanitized)
        elif args.sanitized_input is not None:
            asyncio.run(_async_run_sanitized_cnmc(args.sanitized_input))
        else:
            asyncio.run(
                _async_run(
                    args.send_cnmc,
                    args.consumption_only,
                    args.start_date,
                    args.end_date,
                    args.save_sanitized,
                )
            )
    except (DatadisError, CNMCError, ValueError) as err:
        if args.inspect_sanitized is not None:
            print(f"Offline export inspection failed: {err}")
        else:
            print(f"Live validation failed: {err}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
