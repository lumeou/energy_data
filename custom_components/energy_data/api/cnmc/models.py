"""Normalized results from the CNMC PVPC bill simulator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date
    from decimal import Decimal


@dataclass(frozen=True, slots=True)
class CNMCBillEstimate:
    """A bill estimate returned by the CNMC simulator."""

    start_date: date
    end_date: date
    total_eur: Decimal
    energy_eur: Decimal | None
    power_eur: Decimal | None
    rent_eur: Decimal | None
    tax_eur: Decimal | None
