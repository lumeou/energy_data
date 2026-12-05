"""Async client for the observed Datadis private API."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from ...models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    MeasurementQuality,
    Supply,
)
from .exceptions import (
    DatadisAuthenticationError,
    DatadisConnectionError,
    DatadisInvalidResponse,
    DatadisRateLimitError,
)

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo

TOKEN_URL = "https://datadis.es/nikola-auth/tokens/login"
SUPPLIES_URL = "https://datadis.es/api-private/api/get-supplies-v2"
CONTRACT_URL = "https://datadis.es/api-private/api/get-contract-detail-v2"
CONSUMPTION_URL = "https://datadis.es/api-private/api/get-consumption-data-v2"
MAXIMUM_DEMAND_URL = "https://datadis.es/api-private/api/get-max-power-v2"
REQUEST_TIMEOUT = ClientTimeout(total=180)
HISTORY_YEARS = 2
MEASUREMENT_TYPE_HOURLY = "0"


def oldest_supported_month(today: date) -> date:
    """Return the first month whose start is inside the observed two-year limit."""
    try:
        limit = today.replace(year=today.year - HISTORY_YEARS)
    except ValueError:
        limit = today.replace(year=today.year - HISTORY_YEARS, day=28)
    month = limit.replace(day=1)
    if month < limit:
        return (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return month


def _object_list(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """Read an array of API objects without accepting malformed shapes."""
    value = payload.get(key)
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise DatadisInvalidResponse(f"Invalid Datadis {key} response")
    return value


def _decimal(value: Any, field: str, *, optional: bool = False) -> Decimal | None:
    """Parse a finite decimal value and reject booleans and invalid numbers."""
    if value is None and optional:
        return None
    if isinstance(value, bool) or value is None:
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation, ValueError:
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value") from None
    if not parsed.is_finite() or parsed < 0:
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value")
    return parsed


def _required_decimal(value: Any, field: str) -> Decimal:
    """Parse a required decimal field."""
    parsed = _decimal(value, field)
    if parsed is None:
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value")
    return parsed


def _measurement_quality(obtain_method: str) -> MeasurementQuality:
    """Translate Datadis quality labels to the provider-neutral model."""
    match obtain_method.casefold():
        case "real":
            return "measured"
        case "estimated":
            return "estimated"
        case _:
            return "unknown"


def _date(value: Any, field: str, *, optional: bool = False) -> date | None:
    """Parse a Datadis calendar date."""
    if value in ("", None) and optional:
        return None
    if not isinstance(value, str):
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value")
    try:
        return date.fromisoformat(value.replace("/", "-"))
    except ValueError:
        raise DatadisInvalidResponse(f"Invalid Datadis {field} value") from None


def _local_interval(
    record_date: date, raw_time: Any
) -> tuple[datetime | None, str]:
    """Convert end-of-hour labels, leaving the midnight boundary unresolved."""
    if not isinstance(raw_time, str):
        raise DatadisInvalidResponse("Invalid Datadis consumption time")
    try:
        parsed = time.fromisoformat(raw_time)
    except ValueError:
        raise DatadisInvalidResponse("Invalid Datadis consumption time") from None
    if parsed.minute != 0 or parsed.second != 0 or parsed.microsecond != 0:
        raise DatadisInvalidResponse("Invalid Datadis consumption time")
    local_time = parsed.strftime("%H:%M")
    if parsed.hour == 0:
        return None, local_time
    if parsed.hour > 24:
        raise DatadisInvalidResponse("Unsupported Datadis consumption time")
    return (
        datetime.combine(record_date, time.min) + timedelta(hours=parsed.hour - 1),
        local_time,
    )


def parse_supplies(payload: dict[str, Any]) -> list[Supply]:
    """Normalize the observed supplies response."""
    supplies: list[Supply] = []
    for row in _object_list(payload, "supplies"):
        required = ("cups", "distributorCode", "pointType")
        if any(key not in row for key in required):
            raise DatadisInvalidResponse("Datadis supply is missing required fields")
        cups = row["cups"]
        distributor_code = row["distributorCode"]
        point_type = row["pointType"]
        if (
            not isinstance(cups, str)
            or not cups
            or not isinstance(distributor_code, (str, int))
            or isinstance(distributor_code, bool)
            or not isinstance(point_type, int)
            or isinstance(point_type, bool)
        ):
            raise DatadisInvalidResponse("Invalid Datadis supply")
        supplies.append(
            Supply(
                cups=cups,
                distributor_code=str(distributor_code),
                point_type=point_type,
                valid_from=_date(
                    row.get("validDateFrom"), "validDateFrom", optional=True
                ),
                valid_to=_date(row.get("validDateTo"), "validDateTo", optional=True),
            )
        )
    return supplies


def parse_contracts(payload: dict[str, Any], supply: Supply) -> list[Contract]:
    """Normalize observed contract history fields."""
    contracts: list[Contract] = []
    for row in _object_list(payload, "contract"):
        if any(
            key not in row
            for key in ("startDate", "endDate", "marketer", "contractedPowerkW")
        ):
            raise DatadisInvalidResponse("Datadis contract is missing required fields")
        marketer = row["marketer"]
        raw_power = row["contractedPowerkW"]
        if not isinstance(marketer, str) or not isinstance(raw_power, list):
            raise DatadisInvalidResponse("Invalid Datadis contract")
        power = tuple(
            _required_decimal(item, "contractedPowerkW") for item in raw_power
        )
        contracts.append(
            Contract(
                start_date=_date(row["startDate"], "startDate", optional=True),
                end_date=_date(row["endDate"], "endDate", optional=True),
                marketer=marketer,
                distributor_code=supply.distributor_code,
                contracted_power_kw=power,
            )
        )
    return contracts


def parse_consumption(
    payload: dict[str, Any], timezone: ZoneInfo
) -> list[ConsumptionReading]:
    """Normalize hourly import and optional export readings."""
    rows = _object_list(payload, "timeCurve")
    parsed_rows: list[tuple[dict[str, Any], date, datetime | None, str]] = []
    for row in rows:
        required = ("date", "time", "consumptionKWh", "obtainMethod")
        if any(key not in row for key in required):
            raise DatadisInvalidResponse("Datadis reading is missing required fields")
        local_date = _date(row["date"], "date")
        assert local_date is not None
        local_hour, local_time = _local_interval(local_date, row["time"])
        parsed_rows.append((row, local_date, local_hour, local_time))

    duplicates: dict[datetime, list[int]] = defaultdict(list)
    unresolved_labels: set[tuple[date, str]] = set()
    timestamps: dict[int, datetime | None] = {}
    occurrences: dict[int, int] = {}
    for index, (_, local_date, local_hour, local_time) in enumerate(parsed_rows):
        if local_hour is None:
            label = (local_date, local_time)
            if label in unresolved_labels:
                raise DatadisInvalidResponse(
                    "Duplicate unresolved Datadis consumption interval"
                )
            unresolved_labels.add(label)
            timestamps[index] = None
            occurrences[index] = 0
            continue
        duplicates[local_hour].append(index)

    for local_hour, indexes in duplicates.items():
        fold_zero = local_hour.replace(tzinfo=timezone, fold=0)
        fold_one = local_hour.replace(tzinfo=timezone, fold=1)
        is_ambiguous = fold_zero.utcoffset() != fold_one.utcoffset()
        is_nonexistent = (
            fold_zero.astimezone(UTC).astimezone(timezone).replace(tzinfo=None)
            != local_hour
            and fold_one.astimezone(UTC).astimezone(timezone).replace(tzinfo=None)
            != local_hour
        )
        if is_nonexistent:
            if len(indexes) != 1:
                raise DatadisInvalidResponse(
                    "Duplicate Datadis daylight-saving interval"
                )
            timestamps[indexes[0]] = None
            occurrences[indexes[0]] = 0
            continue
        if is_ambiguous:
            if len(indexes) > 2:
                raise DatadisInvalidResponse(
                    "Duplicate Datadis daylight-saving interval"
                )
            for occurrence, index in enumerate(indexes):
                timestamps[index] = None
                occurrences[index] = occurrence
            continue
        if len(indexes) > 1:
            raise DatadisInvalidResponse("Duplicate Datadis consumption interval")
        timestamps[indexes[0]] = local_hour.replace(tzinfo=timezone)
        occurrences[indexes[0]] = 0

    readings: list[ConsumptionReading] = []
    for index, (row, local_date, _, local_time) in enumerate(parsed_rows):
        obtain_method = row["obtainMethod"]
        if not isinstance(obtain_method, str) or not obtain_method:
            raise DatadisInvalidResponse("Invalid Datadis obtainMethod")
        readings.append(
            ConsumptionReading(
                timestamp=timestamps[index],
                local_date=local_date,
                local_time=local_time,
                consumption_kwh=_required_decimal(
                    row["consumptionKWh"], "consumptionKWh"
                ),
                measurement_quality=_measurement_quality(obtain_method),
                local_occurrence=occurrences[index],
                surplus_kwh=_decimal(
                    row.get("surplusEnergyKWh"), "surplusEnergyKWh", optional=True
                ),
                generation_kwh=_decimal(
                    row.get("generationEnergyKWh"), "generationEnergyKWh", optional=True
                ),
                self_consumption_kwh=_decimal(
                    row.get("selfConsumptionEnergyKWh"),
                    "selfConsumptionEnergyKWh",
                    optional=True,
                ),
                tariff_period=_optional_period(row),
            )
        )
    return readings


def parse_maximum_demand(
    payload: dict[str, Any], timezone: ZoneInfo
) -> list[MaximumDemand]:
    """Normalize observed maximum-demand response fields."""
    readings: list[MaximumDemand] = []
    for row in _object_list(payload, "maxPower"):
        if any(key not in row for key in ("date", "time", "maxPower")):
            raise DatadisInvalidResponse("Datadis maximum demand is missing fields")
        local_date = _date(row["date"], "date")
        if local_date is None or not isinstance(row["time"], str):
            raise DatadisInvalidResponse("Invalid Datadis maximum-demand timestamp")
        try:
            local_timestamp = datetime.strptime(
                f"{row['date']} {row['time']}", "%Y/%m/%d %H:%M"
            ).replace(tzinfo=timezone)
        except ValueError:
            raise DatadisInvalidResponse(
                "Invalid Datadis maximum-demand timestamp"
            ) from None
        readings.append(
            MaximumDemand(
                timestamp=local_timestamp,
                value_kw=_required_decimal(row["maxPower"], "maxPower"),
                tariff_period=_optional_period(row),
            )
        )
    return readings


def _optional_period(row: dict[str, Any]) -> str | None:
    """Read an optional period label without hiding malformed values."""
    period = row.get("period")
    if period is None:
        return None
    if not isinstance(period, str):
        raise DatadisInvalidResponse("Invalid Datadis tariff period")
    return period


def _content_type_kind(content_type: str) -> str:
    """Classify a response media type without exposing arbitrary header values."""
    normalized = content_type.casefold()
    if (
        normalized in {"application/json", "text/json"}
        or normalized.endswith("+json")
    ):
        return "json"
    if normalized == "text/html":
        return "html"
    if normalized == "text/plain":
        return "text"
    return "other"


def _body_kind(body: bytes) -> str:
    """Classify a response body prefix without exposing its contents."""
    prefix = body.lstrip().lower()
    if not prefix:
        return "empty"
    if prefix.startswith((b"{", b"[")):
        return "json_like"
    if prefix.startswith(b"<"):
        return "markup"
    return "text_or_binary"


class DatadisClient:
    """Async client using Home Assistant's shared aiohttp session."""

    def __init__(
        self,
        session: ClientSession,
        username: str,
        password: str,
        timezone: ZoneInfo,
    ) -> None:
        """Initialize the client without retaining or logging response bodies."""
        self._session = session
        self._username = username
        self._password = password
        self._timezone = timezone
        self._token: str | None = None

    def oldest_supported_date(self, today: date) -> date:
        """Return the earliest date supported by the observed Datadis API."""
        return oldest_supported_month(today)

    async def async_authenticate(self) -> None:
        """Obtain a Datadis bearer token."""
        try:
            async with self._session.post(
                TOKEN_URL,
                data={"username": self._username, "password": self._password},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                body = await response.text()
                if (
                    response.status in (401, 403)
                    or "bad credentials" in body.casefold()
                ):
                    raise DatadisAuthenticationError
                if response.status == 200 and body.strip():
                    self._token = body.strip()
                    return
                raise DatadisConnectionError("Datadis authentication failed")
        except DatadisAuthenticationError, DatadisConnectionError:
            raise
        except TimeoutError, ClientError:
            raise DatadisConnectionError(
                "Datadis authentication request failed"
            ) from None

    async def _async_get_json(
        self,
        url: str,
        params: dict[str, str | int] | None = None,
        *,
        retry_auth: bool = True,
    ) -> dict[str, Any]:
        """Make an authenticated GET request and validate its JSON root."""
        if self._token is None:
            await self.async_authenticate()
        try:
            async with self._session.get(
                url,
                params=params,
                headers={"Authorization": f"Bearer {self._token or ''}"},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status == 401 and retry_auth:
                    self._token = None
                    await self.async_authenticate()
                    return await self._async_get_json(url, params, retry_auth=False)
                if response.status == 429:
                    raise DatadisRateLimitError()
                if response.status != 200:
                    raise DatadisConnectionError(
                        "Datadis returned an unsuccessful response"
                    )
                try:
                    body = await response.read()
                    payload = json.loads(body)
                except (json.JSONDecodeError, UnicodeDecodeError) as err:
                    if isinstance(err, json.JSONDecodeError):
                        parse_error = (
                            f"{err.msg} at line {err.lineno}, column {err.colno}"
                        )
                    else:
                        parse_error = "invalid text encoding"
                    raise DatadisInvalidResponse(
                        f"Datadis endpoint {url.rsplit('/', 1)[-1]} returned "
                        "invalid JSON "
                        f"(HTTP {response.status}, "
                        f"content_type={_content_type_kind(response.content_type)}, "
                        f"body_kind={_body_kind(body)}, body_bytes={len(body)}, "
                        f"parse_error={parse_error})"
                    ) from None
                if not isinstance(payload, dict):
                    raise DatadisInvalidResponse(
                        f"Datadis endpoint {url.rsplit('/', 1)[-1]} returned "
                        "non-object JSON"
                    )
                return payload
        except (
            DatadisAuthenticationError,
            DatadisConnectionError,
            DatadisInvalidResponse,
            DatadisRateLimitError,
        ):
            raise
        except TimeoutError, ClientError:
            raise DatadisConnectionError("Datadis request failed") from None

    async def async_get_supplies(self) -> list[Supply]:
        """Return supplies accessible by the account."""
        return parse_supplies(await self._async_get_json(SUPPLIES_URL))

    async def async_get_contracts(self, supply: Supply) -> list[Contract]:
        """Return the observed contract history for a supply."""
        payload = await self._async_get_json(
            CONTRACT_URL,
            {"cups": supply.cups, "distributorCode": supply.distributor_code},
        )
        return parse_contracts(payload, supply)

    async def async_get_consumption(
        self, supply: Supply, start_date: date, end_date: date
    ) -> list[ConsumptionReading]:
        """Return hourly readings, clamped to the observed history window."""
        earliest = oldest_supported_month(datetime.now(self._timezone).date())
        start_date = max(start_date, earliest)
        if start_date > end_date:
            return []
        params: dict[str, str | int] = {
            "cups": supply.cups,
            "distributorCode": supply.distributor_code,
            "startDate": start_date.strftime("%Y/%m"),
            "endDate": end_date.strftime("%Y/%m"),
            "measurementType": MEASUREMENT_TYPE_HOURLY,
            "pointType": supply.point_type,
        }
        payload = await self._async_get_json(CONSUMPTION_URL, params)
        return await asyncio.to_thread(parse_consumption, payload, self._timezone)

    async def async_get_maximum_demand(
        self, supply: Supply, start_date: date, end_date: date
    ) -> list[MaximumDemand]:
        """Return maximum-demand readings, clamped to the observed history window."""
        earliest = oldest_supported_month(datetime.now(self._timezone).date())
        start_date = max(start_date, earliest)
        if start_date > end_date:
            return []
        params: dict[str, str | int] = {
            "cups": supply.cups,
            "distributorCode": supply.distributor_code,
            "startDate": start_date.strftime("%Y/%m"),
            "endDate": end_date.strftime("%Y/%m"),
        }
        payload = await self._async_get_json(MAXIMUM_DEMAND_URL, params)
        return await asyncio.to_thread(parse_maximum_demand, payload, self._timezone)
