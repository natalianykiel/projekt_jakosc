"""Testy jednostkowe modelu: wartości domyślne i etykiety stanów widoczne dla użytkownika.

Dodane po analizie mutantów, które przeżyły pierwszy przebieg testów mutacyjnych
(zmiana wartości domyślnych i etykiet nie była wykrywana).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from library_lending.models import (
    Copy,
    CopyStatus,
    Loan,
    Reader,
    ReaderType,
    Reservation,
    ReservationStatus,
)

from helpers import START

pytestmark = pytest.mark.unit


def test_new_objects_have_safe_defaults() -> None:
    copy = Copy("EGZ-1", "9780306406157")
    reader = Reader("CZ-1", "Ola", ReaderType.STUDENT)
    loan = Loan("WYP-1", "EGZ-1", "CZ-1", START, START)
    reservation = Reservation("REZ-1", "9780306406157", "CZ-1", START)

    assert copy.status is CopyStatus.AVAILABLE
    assert reader.balance_due == Decimal("0.00")
    assert (loan.renewals, loan.returned_on, loan.fine) == (0, None, Decimal("0.00"))
    assert reservation.status is ReservationStatus.WAITING
    assert (reservation.copy_id, reservation.pickup_deadline) == (None, None)


@pytest.mark.parametrize(
    ("status", "label"),
    [
        (ReaderType.STUDENT, "student"),
        (ReaderType.EMPLOYEE, "pracownik"),
        (CopyStatus.AVAILABLE, "dostępny"),
        (CopyStatus.ON_LOAN, "wypożyczony"),
        (CopyStatus.ON_HOLD, "odłożony dla rezerwującego"),
        (ReservationStatus.WAITING, "oczekuje w kolejce"),
        (ReservationStatus.READY, "gotowa do odbioru"),
        (ReservationStatus.FULFILLED, "zrealizowana"),
        (ReservationStatus.CANCELLED, "anulowana"),
        (ReservationStatus.EXPIRED, "wygasła"),
    ],
)
def test_polish_labels_shown_to_users(status: object, label: str) -> None:
    assert getattr(status, "value") == label


def test_pickup_is_not_expired_without_deadline() -> None:
    reservation = Reservation("REZ-1", "9780306406157", "CZ-1", START,
                              status=ReservationStatus.READY)
    assert not reservation.is_pickup_expired(START.replace(year=2030))
