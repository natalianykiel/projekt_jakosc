"""Model domenowy: książki, egzemplarze, czytelnicy, wypożyczenia i rezerwacje."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional

from library_lending.money import ZERO


class ReaderType(Enum):
    """Kategoria czytelnika — decyduje o limicie i okresie wypożyczenia."""

    STUDENT = "student"
    EMPLOYEE = "pracownik"


class CopyStatus(Enum):
    """Stan egzemplarza (diagram przejść stanów w README)."""

    AVAILABLE = "dostępny"
    ON_LOAN = "wypożyczony"
    ON_HOLD = "odłożony dla rezerwującego"


class ReservationStatus(Enum):
    """Stan rezerwacji tytułu."""

    WAITING = "oczekuje w kolejce"
    READY = "gotowa do odbioru"
    FULFILLED = "zrealizowana"
    CANCELLED = "anulowana"
    EXPIRED = "wygasła"


ACTIVE_RESERVATION_STATUSES = frozenset({ReservationStatus.WAITING, ReservationStatus.READY})


@dataclass
class Book:
    """Tytuł w katalogu (identyfikowany numerem ISBN)."""

    isbn: str
    title: str
    author: str


@dataclass
class Copy:
    """Fizyczny egzemplarz książki."""

    copy_id: str
    isbn: str
    status: CopyStatus = CopyStatus.AVAILABLE


@dataclass
class Reader:
    """Czytelnik biblioteki wraz z bieżącym zadłużeniem."""

    reader_id: str
    name: str
    reader_type: ReaderType
    balance_due: Decimal = ZERO


@dataclass
class Loan:
    """Wypożyczenie egzemplarza przez czytelnika."""

    loan_id: str
    copy_id: str
    reader_id: str
    loan_date: dt.date
    due_date: dt.date
    renewals: int = 0
    returned_on: Optional[dt.date] = None
    fine: Decimal = ZERO

    @property
    def is_active(self) -> bool:
        """Wypożyczenie trwa, dopóki egzemplarz nie zostanie zwrócony."""
        return self.returned_on is None

    def is_overdue(self, today: dt.date) -> bool:
        """Przeterminowane = aktywne i dzisiejsza data jest późniejsza niż termin zwrotu."""
        return self.is_active and today > self.due_date


@dataclass
class Reservation:
    """Rezerwacja tytułu; w stanie READY wskazuje odłożony egzemplarz."""

    reservation_id: str
    isbn: str
    reader_id: str
    created_on: dt.date
    status: ReservationStatus = ReservationStatus.WAITING
    copy_id: Optional[str] = None
    pickup_deadline: Optional[dt.date] = None

    @property
    def is_active(self) -> bool:
        """Aktywna rezerwacja to taka, która czeka w kolejce lub na odbiór."""
        return self.status in ACTIVE_RESERVATION_STATUSES

    def is_pickup_expired(self, today: dt.date) -> bool:
        """Czy minął termin odbioru odłożonego egzemplarza."""
        return (
            self.status is ReservationStatus.READY
            and self.pickup_deadline is not None
            and today > self.pickup_deadline
        )
