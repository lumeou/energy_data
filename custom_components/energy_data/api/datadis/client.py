"""Async client for the observed Datadis private API."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from ...local_time import resolve_interval_start_from_end_label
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


def _local_interval_start(
    record_date: date, raw_time: Any, timezone: ZoneInfo
) -> tuple[datetime | None, str | None, bool]:
    """Resolve an interval start from Datadis' local end-time label."""
    if not isinstance(raw_time, str):
        raise DatadisInvalidResponse("Invalid Datadis consumption time")
    try:
        interval_start, is_ambiguous = resolve_interval_start_from_end_label(
            record_date, raw_time, timezone
        )
    except ValueError:
        raise DatadisInvalidResponse("Invalid Datadis consumption time") from None
    local_time = (
        interval_start.astimezone(timezone).strftime("%H:%M")
        if interval_start is not None
        else None
    )
    return interval_start, local_time, is_ambiguous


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
    parsed_rows: list[
        tuple[dict[str, Any], date, datetime | None, str | None, bool, str]
    ] = []
    for row in rows:
        required = ("date", "time", "consumptionKWh", "obtainMethod")
        if any(key not in row for key in required):
            raise DatadisInvalidResponse("Datadis reading is missing required fields")
        local_date = _date(row["date"], "date")
        assert local_date is not None
        interval_start, local_time, ambiguous_end = _local_interval_start(
            local_date, row["time"], timezone
        )
        parsed_rows.append(
            (row, local_date, interval_start, local_time, ambiguous_end, row["time"])
        )

    duplicates: dict[datetime, list[int]] = defaultdict(list)
    unresolved: dict[tuple[date, str], list[int]] = defaultdict(list)
    ambiguous_labels: set[tuple[date, str]] = set()
    timestamps: dict[int, datetime | None] = {}
    occurrences: dict[int, int] = {}
    for index, (
        _,
        local_date,
        interval_start,
        _,
        ambiguous_end,
        source_time,
    ) in enumerate(parsed_rows):
        if interval_start is None:
            label = (local_date, source_time)
            unresolved[label].append(index)
            if ambiguous_end:
                ambiguous_labels.add(label)
            continue
        duplicates[interval_start.astimezone(UTC)].append(index)

    for label, indexes in unresolved.items():
        if len(indexes) > 1 and (
            label not in ambiguous_labels or len(indexes) > 2
        ):
            raise DatadisInvalidResponse(
                "Duplicate Datadis daylight-saving interval"
            )
        for occurrence, index in enumerate(indexes):
            timestamps[index] = None
            occurrences[index] = occurrence

    for interval_start, indexes in duplicates.items():
        if len(indexes) > 1:
            raise DatadisInvalidResponse("Duplicate Datadis consumption interval")
        for index in indexes:
            timestamps[index] = interval_start.astimezone(timezone)
            occurrences[index] = 0

    readings: list[ConsumptionReading] = []
    for index, (
        row,
        source_date,
        interval_start,
        local_time,
        _,
        source_time,
    ) in enumerate(parsed_rows):
        obtain_method = row["obtainMethod"]
        if not isinstance(obtain_method, str) or not obtain_method:
            raise DatadisInvalidResponse("Invalid Datadis obtainMethod")
        local_date = (
            interval_start.astimezone(timezone).date()
            if interval_start is not None
            else source_date
        )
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
                source_date=source_date,
                source_time=source_time,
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
        return await self._async_request_json(
            url, params=params, retry_auth=retry_auth
        )

    async def _async_request_json(
        self,
        url: str,
        params: dict[str, str | int] | None = None,
        *,
        retry_auth: bool = True,
    ) -> dict[str, Any]:
        """Make an authenticated request and validate its JSON root."""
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
                    return await self._async_request_json(
                        url,
                        params,
                        retry_auth=False,
                    )
                if response.status == 401:
                    raise DatadisAuthenticationError(
                        "Datadis rejected the authenticated request"
                    )
                if response.status == 429:
                    raise DatadisRateLimitError()
                if response.status != 200:
                    raise DatadisConnectionError(
                        f"Datadis returned HTTP {response.status}"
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
