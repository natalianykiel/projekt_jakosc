"""Polityka wypożyczeń — wszystkie parametry reguł biznesowych w jednym miejscu."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict

from library_lending.models import ReaderType
from library_lending.money import ZERO, to_money


def _default_loan_days() -> Dict[ReaderType, int]:
    return {ReaderType.STUDENT: 30, ReaderType.EMPLOYEE: 60}


def _default_max_loans() -> Dict[ReaderType, int]:
    return {ReaderType.STUDENT: 5, ReaderType.EMPLOYEE: 10}


@dataclass(frozen=True)
class LendingPolicy:
    """Parametry reguł RB-01 – RB-07.

    Wartości domyślne odpowiadają regulaminowi opisanemu w README.
    """

    loan_days: Dict[ReaderType, int] = field(default_factory=_default_loan_days)
    max_loans: Dict[ReaderType, int] = field(default_factory=_default_max_loans)
    max_renewals: int = 2
    renewal_days: int = 30
    daily_fine: Decimal = Decimal("0.50")
    max_fine_per_loan: Decimal = Decimal("30.00")
    block_threshold: Decimal = Decimal("10.00")
    max_active_reservations: int = 3
    pickup_days: int = 3

    def __post_init__(self) -> None:
        for reader_type in ReaderType:
            if self.loan_days.get(reader_type, 0) <= 0:
                raise ValueError(f"Brak dodatniego okresu wypożyczenia dla: {reader_type.value}.")
            if self.max_loans.get(reader_type, 0) <= 0:
                raise ValueError(f"Brak dodatniego limitu wypożyczeń dla: {reader_type.value}.")
        positive = (self.renewal_days, self.max_active_reservations, self.pickup_days)
        if min(positive) <= 0 or self.max_renewals < 0:
            raise ValueError("Liczby dni i limity w polityce muszą być dodatnie.")
        if min(self.daily_fine, self.max_fine_per_loan) < ZERO or self.block_threshold <= ZERO:
            raise ValueError("Stawki kar nie mogą być ujemne, a próg blokady musi być dodatni.")

    def loan_period(self, reader_type: ReaderType) -> int:
        """RB-02: liczba dni wypożyczenia dla kategorii czytelnika."""
        return self.loan_days[reader_type]

    def due_date(self, reader_type: ReaderType, loan_date: dt.date) -> dt.date:
        """RB-02: termin zwrotu = data wypożyczenia + okres wypożyczenia."""
        return loan_date + dt.timedelta(days=self.loan_period(reader_type))

    def max_active_loans(self, reader_type: ReaderType) -> int:
        """RB-01: maksymalna liczba jednoczesnych wypożyczeń."""
        return self.max_loans[reader_type]

    @staticmethod
    def days_overdue(due_date: dt.date, return_date: dt.date) -> int:
        """Liczba dni po terminie; zwrot w dniu terminu lub wcześniej to 0 dni."""
        return max(0, (return_date - due_date).days)

    def calculate_fine(self, due_date: dt.date, return_date: dt.date) -> Decimal:
        """RB-04: stawka dzienna × dni po terminie, nie więcej niż limit kary."""
        days = self.days_overdue(due_date, return_date)
        return to_money(min(self.daily_fine * days, self.max_fine_per_loan))

    def blocks_account(self, balance_due: Decimal) -> bool:
        """RB-03: czy zadłużenie osiąga próg blokady konta."""
        return balance_due >= self.block_threshold
