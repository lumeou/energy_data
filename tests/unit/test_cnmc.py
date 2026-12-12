"""Offline tests for the opt-in CNMC client."""

import base64
import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from aiohttp import ClientError

from custom_components.energy_data.api.cnmc.client import (
    CNMCClient,
    _parse_amount,
    _parse_estimate,
    build_consumption_csv,
)
from custom_components.energy_data.api.cnmc.exceptions import (
    CNMCConnectionError,
    CNMCIncompleteConsumption,
    CNMCInvalidResponse,
    CNMCRateLimitError,
)
from custom_components.energy_data.api.datadis.client import parse_consumption
from custom_components.energy_data.models import ConsumptionReading


def _readings(start: date, days: int, timezone: ZoneInfo) -> list[ConsumptionReading]:
    start_utc = datetime.combine(start, time.min, tzinfo=timezone).astimezone(UTC)
    hours = int(
        (
            datetime.combine(
                start + timedelta(days=days), time.min, tzinfo=timezone
            ).astimezone(UTC)
            - start_utc
        ).total_seconds()
        // 3600
    )
    readings = []
    for offset in range(hours):
        timestamp = start_utc + timedelta(hours=offset)
        local = timestamp.astimezone(timezone)
        readings.append(
            ConsumptionReading(
                timestamp=timestamp,
                local_date=local.date(),
                local_time=local.strftime("%H:%M"),
                consumption_kwh=Decimal("0.125"),
                measurement_quality="measured",
            )
        )
    return readings


class _Response:
    def __init__(
        self,
        status: int,
        *,
        text: str = "",
        payload: object | None = None,
        json_error: Exception | None = None,
    ) -> None:
        self.status = status
        self._text = text
        self._payload = payload
        self._json_error = json_error

    async def __aenter__(self) -> _Response:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def text(self) -> str:
        return self._text

    async def json(self) -> object | None:
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class _Session:
    def __init__(
        self,
        *,
        post_response: _Response | None = None,
        get_response: _Response | None = None,
        post_error: Exception | None = None,
        get_error: Exception | None = None,
    ) -> None:
        self.post_args: tuple | None = None
        self.get_args: tuple | None = None
        self.post_response = post_response or _Response(200, text="curve123-file.csv")
        self.get_response = get_response or _Response(
            200,
            payload={
                "graficoGastoTotalActual": {
                    "importeTotal": 8.25,
                    "importeEnergia": 3.2,
                    "importePotencia": 2.1,
                    "importeAlquiler": 0.4,
                    "importeIVA": 2.55,
                }
            },
        )
        self.post_error = post_error
        self.get_error = get_error

    def post(self, *args: object, **kwargs: object) -> _Response:
        self.post_args = (args, kwargs)
        if self.post_error is not None:
            raise self.post_error
        return self.post_response

    def get(self, *args: object, **kwargs: object) -> _Response:
        self.get_args = (args, kwargs)
        if self.get_error is not None:
            raise self.get_error
        return self.get_response


def test_curve_csv_requires_complete_measured_hours_and_contains_no_metadata() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    readings = _readings(start, 2, timezone)

    curve = build_consumption_csv(
        "ES0000000000000000AA",
        readings,
        start,
        date(2026, 12, 2),
        timezone,
    )

    lines = curve.splitlines()
    assert lines[0] == "CUPS;Fecha;Hora;Consumo;Metodo_obtencion"
    assert len(lines) == 49
    assert lines[1].startswith("ES0000000000000000AA;01/12/2026;1;0,125;R")


def test_datadis_end_labels_export_as_correct_cnmc_hour_ends() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 1, 1)
    labels = [f"{hour:02d}:00" for hour in range(1, 24)] + ["00:00"]
    raw_rows = [
        {
            "date": day.strftime("%Y/%m/%d"),
            "time": label,
            "consumptionKWh": "0.5",
            "obtainMethod": "Real",
        }
        for day in (start, start + timedelta(days=1))
        for label in labels
    ]
    readings = parse_consumption({"timeCurve": raw_rows}, timezone)

    curve = build_consumption_csv(
        "ES0000000000000000AA",
        readings,
        start,
        start + timedelta(days=1),
        timezone,
    )
    lines = curve.splitlines()

    assert len(lines) == 49
    assert lines[1].split(";")[1:3] == ["01/01/2026", "1"]
    assert lines[24].split(";")[1:3] == ["01/01/2026", "24"]
    assert lines[-1].split(";")[1:3] == ["02/01/2026", "24"]


@pytest.mark.asyncio
async def test_incomplete_curve_is_rejected_before_any_http_request() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    readings = _readings(start, 2, timezone)[:-1]
    session = _Session()
    client = CNMCClient(session, timezone)

    with pytest.raises(CNMCIncompleteConsumption):
        await client.async_calculate_bill(
            "ES0000000000000000AA",
            "28013",
            readings,
            start,
            date(2026, 12, 2),
            (Decimal("4.6"), Decimal("4.6")),
        )

    assert session.post_args is None


def test_curve_rejects_estimated_and_duplicate_intervals() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    readings = _readings(start, 2, timezone)
    estimated = [
        replace(readings[0], measurement_quality="estimated"),
        *readings[1:],
    ]
    duplicated = [*readings, readings[0]]

    with pytest.raises(CNMCIncompleteConsumption, match="unambiguous measured"):
        build_consumption_csv(
            "ES0000000000000000AA",
            estimated,
            start,
            date(2026, 12, 2),
            timezone,
        )
    with pytest.raises(CNMCIncompleteConsumption, match="Duplicate CNMC"):
        build_consumption_csv(
            "ES0000000000000000AA",
            duplicated,
            start,
            date(2026, 12, 2),
            timezone,
        )


@pytest.mark.asyncio
async def test_cnmc_client_posts_curve_and_parses_bill_components() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    session = _Session()
    client = CNMCClient(session, timezone)

    estimate = await client.async_calculate_bill(
        "ES0000000000000000AA",
        "28013",
        _readings(start, 2, timezone),
        start,
        date(2026, 12, 2),
        (Decimal("4.6"), Decimal("4.6")),
    )

    assert estimate.total_eur == Decimal("8.25")
    assert estimate.energy_eur == Decimal("3.2")
    assert estimate.power_eur == Decimal("2.1")
    assert estimate.rent_eur == Decimal("0.4")
    assert estimate.tax_eur == Decimal("2.55")

    post_args, post_kwargs = session.post_args
    payload = post_kwargs["json"]
    encoded = payload["file"].split(",", maxsplit=1)[1]
    assert "ES0000000000000000AA" in base64.b64decode(encoded).decode("utf-8")
    _, get_kwargs = session.get_args
    assert get_kwargs["params"]["codigoPostal"] == "28013"
    assert get_kwargs["params"]["curvaConsumo"] == "curve123"
    assert get_kwargs["params"]["autoconsumo"] == "false"
    assert get_kwargs["params"]["energiaAutoconsumo"] == "0"
    assert get_kwargs["params"]["potenciaAutoconsumo"] == "0"


@pytest.mark.asyncio
async def test_cnmc_client_sends_self_consumption_and_installed_power() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    readings = [
        replace(item, self_consumption_kwh=Decimal("0.25"))
        for item in _readings(start, 2, timezone)
    ]
    session = _Session()
    client = CNMCClient(session, timezone)

    await client.async_calculate_bill(
        "ES0000000000000000AA",
        "28013",
        readings,
        start,
        date(2026, 12, 2),
        (Decimal("4.6"), Decimal("4.6")),
        autoconsumption=True,
        autoconsumption_power_kw=Decimal("5.2"),
    )

    _, get_kwargs = session.get_args
    assert get_kwargs["params"]["autoconsumo"] == "true"
    assert get_kwargs["params"]["energiaAutoconsumo"] == "12.00"
    assert get_kwargs["params"]["potenciaAutoconsumo"] == "5.2"


@pytest.mark.asyncio
async def test_cnmc_client_rejects_missing_installed_pv_power_before_upload() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    session = _Session()
    client = CNMCClient(session, timezone)

    with pytest.raises(CNMCIncompleteConsumption, match="installed PV power"):
        await client.async_calculate_bill(
            "ES0000000000000000AA",
            "28013",
            _readings(start, 2, timezone),
            start,
            date(2026, 12, 2),
            (Decimal("4.6"), Decimal("4.6")),
            autoconsumption=True,
        )

    assert session.post_args is None


@pytest.mark.parametrize(
    ("cups", "start", "end"),
    [
        ("bad;CUPS", date(2026, 12, 1), date(2026, 12, 2)),
        ("ES0000000000000000AA", date(2026, 12, 2), date(2026, 12, 1)),
        ("ES0000000000000000AA", date(2026, 12, 1), date(2026, 12, 1)),
    ],
)
def test_curve_rejects_unsafe_identity_and_short_or_empty_period(
    cups: str, start: date, end: date
) -> None:
    with pytest.raises(CNMCIncompleteConsumption):
        build_consumption_csv(
            cups,
            _readings(start, 2, ZoneInfo("Europe/Madrid")),
            start,
            end,
            ZoneInfo("Europe/Madrid"),
        )


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_Response(429), CNMCRateLimitError),
        (_Response(503), CNMCConnectionError),
        (_Response(200, text="Aviso: curve rejected"), CNMCInvalidResponse),
        (_Response(200, text="not-a-curve-id"), CNMCInvalidResponse),
    ],
)
async def test_upload_errors_are_normalized_before_bill_calculation(
    response: _Response, error: type[Exception]
) -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    session = _Session(post_response=response)
    client = CNMCClient(session, timezone)

    with pytest.raises(error):
        await client.async_calculate_bill(
            "ES0000000000000000AA",
            "28013",
            _readings(start, 2, timezone),
            start,
            date(2026, 12, 2),
            (Decimal("4.6"), Decimal("4.6")),
        )

    assert session.get_args is None


@pytest.mark.parametrize(
    ("post_error", "get_error"),
    [
        (TimeoutError(), None),
        (ClientError("synthetic transport failure"), None),
        (None, TimeoutError()),
        (None, ClientError("synthetic transport failure")),
    ],
)
async def test_transport_failures_are_reported_without_response_details(
    post_error: Exception | None,
    get_error: Exception | None,
) -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    client = CNMCClient(
        _Session(post_error=post_error, get_error=get_error),
        timezone,
    )

    with pytest.raises(CNMCConnectionError):
        await client.async_calculate_bill(
            "ES0000000000000000AA",
            "28013",
            _readings(start, 2, timezone),
            start,
            date(2026, 12, 2),
            (Decimal("4.6"), Decimal("4.6")),
        )


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_Response(429), CNMCRateLimitError),
        (_Response(503), CNMCConnectionError),
        (_Response(200, payload=[]), CNMCInvalidResponse),
        (
            _Response(
                200,
                json_error=json.JSONDecodeError("synthetic malformed JSON", "", 0),
            ),
            CNMCConnectionError,
        ),
    ],
)
async def test_calculation_response_errors_are_normalized(
    response: _Response, error: type[Exception]
) -> None:
    timezone = ZoneInfo("Europe/Madrid")
    start = date(2026, 12, 1)
    client = CNMCClient(_Session(get_response=response), timezone)

    with pytest.raises(error):
        await client.async_calculate_bill(
            "ES0000000000000000AA",
            "28013",
            _readings(start, 2, timezone),
            start,
            date(2026, 12, 2),
            (Decimal("4.6"), Decimal("4.6")),
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"graficoGastoTotalActual": []},
        {"graficoGastoTotalActual": {"importeEnergia": 1}},
    ],
)
def test_bill_parser_rejects_missing_or_malformed_totals(payload: dict) -> None:
    with pytest.raises(CNMCInvalidResponse):
        _parse_estimate(payload, date(2026, 12, 1), date(2026, 12, 2))


@pytest.mark.parametrize("value", [True, "not-a-number", float("nan"), float("inf")])
def test_bill_amount_parser_rejects_invalid_values(value: object) -> None:
    with pytest.raises(CNMCInvalidResponse):
        _parse_amount(value, required=True)


def test_bill_parser_preserves_absent_optional_components() -> None:
    estimate = _parse_estimate(
        {"graficoGastoTotalActual": {"importeTotal": "12.5"}},
        date(2026, 12, 1),
        date(2026, 12, 2),
    )

    assert estimate.total_eur == Decimal("12.5")
    assert estimate.energy_eur is None
    assert estimate.power_eur is None
