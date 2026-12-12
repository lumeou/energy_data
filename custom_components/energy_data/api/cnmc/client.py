"""Opt-in client for the observed CNMC web-simulator endpoints."""

from __future__ import annotations

import base64
import csv
import json
import re
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from decimal import Decimal, InvalidOperation
from io import StringIO
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .exceptions import (
    CNMCConnectionError,
    CNMCIncompleteConsumption,
    CNMCInvalidResponse,
    CNMCRateLimitError,
)
from .models import CNMCBillEstimate

if TYPE_CHECKING:
    from ...models import ConsumptionReading

UPLOAD_URL = "https://comparador.cnmc.gob.es/api/publico/facturaluz/cargar/curvaConsumo"
CALCULATE_URL = "https://comparador.cnmc.gob.es/api/publico/ofertas/pvpc"
REQUEST_TIMEOUT = ClientTimeout(total=180)
_FILE_ID_PATTERN = re.compile(r"([^\d\r\n]+\d+)-[^\r\n]*")


def build_consumption_csv(
    cups: str,
    readings: list[ConsumptionReading],
    start_date: date,
    end_date: date,
    timezone: tzinfo,
) -> str:
    """Build the complete measured curve required by the CNMC simulator."""
    if not cups or any(character in cups for character in ";\r\n"):
        raise CNMCIncompleteConsumption("Invalid CUPS for CNMC simulation")
    if start_date > end_date:
        raise CNMCIncompleteConsumption("CNMC simulation period is empty")

    start_utc = datetime.combine(start_date, time.min, tzinfo=timezone).astimezone(UTC)
    end_utc = datetime.combine(
        end_date + timedelta(days=1), time.min, tzinfo=timezone
    ).astimezone(UTC)
    expected_timestamps = {
        int((start_utc + timedelta(hours=hour)).timestamp())
        for hour in range(int((end_utc - start_utc).total_seconds() // 3600))
    }
    if len(expected_timestamps) <= 24:
        raise CNMCIncompleteConsumption(
            "CNMC requires more than one day of measured consumption"
        )

    selected = [item for item in readings if start_date <= item.local_date <= end_date]
    actual: dict[int, ConsumptionReading] = {}
    for reading in selected:
        if not reading.is_real or reading.timestamp is None:
            raise CNMCIncompleteConsumption(
                "CNMC requires unambiguous measured consumption"
            )
        timestamp = int(reading.timestamp.timestamp())
        if timestamp in actual:
            raise CNMCIncompleteConsumption("Duplicate CNMC consumption interval")
        actual[timestamp] = reading

    if set(actual) != expected_timestamps:
        raise CNMCIncompleteConsumption(
            "CNMC requires complete hourly consumption for the selected period"
        )

    output = StringIO()
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(("CUPS", "Fecha", "Hora", "Consumo", "Metodo_obtencion"))
    for timestamp in sorted(actual):
        reading = actual[timestamp]
        if reading.timestamp is None:
            raise CNMCIncompleteConsumption(
                "CNMC requires unambiguous measured consumption"
            )
        local_time = reading.timestamp.astimezone(timezone)
        amount = reading.consumption_kwh.quantize(Decimal("0.001"))
        writer.writerow(
            (
                cups,
                local_time.strftime("%d/%m/%Y"),
                local_time.hour + 1,
                format(amount, "f").replace(".", ","),
                "R",
            )
        )
    return output.getvalue()


class CNMCClient:
    """Submit explicitly authorized consumption data to the CNMC simulator."""

    def __init__(self, session: ClientSession, timezone: tzinfo) -> None:
        """Initialize the client with Home Assistant's shared session."""
        self._session = session
        self._timezone = timezone

    async def async_calculate_bill(
        self,
        cups: str,
        postal_code: str,
        readings: list[ConsumptionReading],
        start_date: date,
        end_date: date,
        power_periods_kw: tuple[Decimal, Decimal],
        *,
        autoconsumption: bool = False,
        autoconsumption_power_kw: Decimal | None = None,
    ) -> CNMCBillEstimate:
        """Upload one complete consumption curve and request its PVPC estimate."""
        csv_content = build_consumption_csv(
            cups, readings, start_date, end_date, self._timezone
        )
        self_consumption_kwh = Decimal(0)
        pv_power_kw = Decimal(0)
        if autoconsumption:
            if (
                autoconsumption_power_kw is None
                or not autoconsumption_power_kw.is_finite()
                or autoconsumption_power_kw <= 0
            ):
                raise CNMCIncompleteConsumption(
                    "CNMC autoconsumption requires installed PV power"
                )
            pv_power_kw = autoconsumption_power_kw
            selected = [
                item for item in readings if start_date <= item.local_date <= end_date
            ]
            if any(item.self_consumption_kwh is None for item in selected):
                raise CNMCIncompleteConsumption(
                    "CNMC requires complete measured self-consumption"
                )
            self_consumption_kwh = sum(
                (
                    item.self_consumption_kwh
                    for item in selected
                    if item.self_consumption_kwh is not None
                ),
                Decimal(0),
            )
        encoded_curve = base64.b64encode(csv_content.encode("utf-8")).decode("ascii")
        try:
            async with self._session.post(
                UPLOAD_URL,
                json={"file": f"data:text/csv;base64,{encoded_curve}"},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status == 429:
                    raise CNMCRateLimitError
                if response.status != 200:
                    raise CNMCConnectionError("CNMC upload request failed")
                file_response = (await response.text()).strip()
        except CNMCRateLimitError, CNMCConnectionError:
            raise
        except TimeoutError, ClientError:
            raise CNMCConnectionError("CNMC upload request failed") from None

        if file_response.startswith("Aviso:"):
            raise CNMCInvalidResponse("CNMC could not accept the consumption curve")
        match = _FILE_ID_PATTERN.fullmatch(file_response)
        if match is None:
            raise CNMCInvalidResponse("CNMC returned an invalid curve identifier")
        file_id = match.group(1)

        period_start = start_date - timedelta(days=1)
        start_timestamp = int(
            datetime.combine(period_start, time.min, tzinfo=self._timezone).timestamp()
            * 1000
        )
        end_timestamp = int(
            datetime.combine(end_date, time.min, tzinfo=self._timezone).timestamp()
            * 1000
        )
        params = {
            "tipoContador": "I",
            "periodoFacturacion": f"{period_start.isoformat()},{end_date.isoformat()}",
            "codigoPostal": postal_code,
            "bonoSocial": "false",
            "tipoConsumidor": "1",
            "categoria": "1",
            "contador": "1",
            "potenciaPrimeraFranja": format(power_periods_kw[0], "f"),
            "potenciaSegundaFranja": format(power_periods_kw[1], "f"),
            "consumo1": "0",
            "consumo2": "0",
            "consumo3": "0",
            "curvaConsumo": file_id,
            "vivienda": "false",
            "tarifa": "4",
            "calculoAntiguo": "false",
            "autoconsumo": str(autoconsumption).lower(),
            "perfilConsumo": "0",
            "fechaInicio": period_start.isoformat(),
            "fechaFin": end_date.isoformat(),
            "energiaAutoconsumo": format(self_consumption_kwh, "f"),
            "potenciaAutoconsumo": format(pv_power_kw, "f"),
            "inicioPFacturacion": str(start_timestamp),
            "finPFacturacion": str(end_timestamp),
        }
        try:
            async with self._session.get(
                CALCULATE_URL,
                params=params,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status == 429:
                    raise CNMCRateLimitError
                if response.status != 200:
                    raise CNMCConnectionError("CNMC calculation request failed")
                payload = await response.json()
        except CNMCRateLimitError, CNMCConnectionError:
            raise
        except TimeoutError, ClientError, json.JSONDecodeError:
            raise CNMCConnectionError("CNMC calculation request failed") from None
        if not isinstance(payload, dict):
            raise CNMCInvalidResponse("CNMC returned an invalid calculation")
        return _parse_estimate(payload, start_date, end_date)


def _parse_estimate(
    payload: dict[str, Any], start_date: date, end_date: date
) -> CNMCBillEstimate:
    """Normalize only the documented-by-reference cost fields."""
    totals = payload.get("graficoGastoTotalActual")
    if not isinstance(totals, dict):
        raise CNMCInvalidResponse("CNMC returned no bill totals")

    total = _parse_amount(totals.get("importeTotal"), required=True)
    if total is None:
        raise CNMCInvalidResponse("CNMC returned no total amount")
    return CNMCBillEstimate(
        start_date=start_date,
        end_date=end_date,
        total_eur=total,
        energy_eur=_parse_amount(totals.get("importeEnergia")),
        power_eur=_parse_amount(totals.get("importePotencia")),
        rent_eur=_parse_amount(totals.get("importeAlquiler")),
        tax_eur=_parse_amount(totals.get("importeIVA")),
    )


def _parse_amount(value: Any, *, required: bool = False) -> Decimal | None:
    """Parse a finite CNMC bill component, preserving absent optional fields."""
    if value is None and not required:
        return None
    if isinstance(value, bool) or value is None:
        raise CNMCInvalidResponse("CNMC returned an invalid bill amount")
    try:
        amount = Decimal(str(value))
    except InvalidOperation, ValueError:
        raise CNMCInvalidResponse("CNMC returned an invalid bill amount") from None
    if not amount.is_finite():
        raise CNMCInvalidResponse("CNMC returned an invalid bill amount")
    return amount
