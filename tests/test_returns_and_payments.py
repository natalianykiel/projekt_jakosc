"""Testy integracyjne zwrotów, kar i wpłat (RB-04, RB-07, RB-08) oraz odporności na awarie."""

from __future__ import annotations

import logging
from decimal import Decimal
from unittest.mock import Mock

import pytest

from library_lending.clock import FixedClock
from library_lending.errors import InvalidOperationError, InvalidPaymentError, NotFoundError
from library_lending.models import Book, Copy, CopyStatus, Reader, ReservationStatus
from library_lending.notifications import Notifier
from library_lending.service import LibraryService

from helpers import START, snapshot

pytestmark = pytest.mark.integration


def test_return_on_time_has_no_fine(library: LibraryService, clock: FixedClock,
                                    student: Reader, copy: Copy) -> None:
    loan = library.borrow(student.reader_id, copy.copy_id)
    clock.advance(30)
    returned = library.return_copy(copy.copy_id)
    assert returned is loan
    assert (loan.returned_on, loan.fine) == (clock.today(), Decimal("0.00"))
    assert not loan.is_active
    assert copy.status is CopyStatus.AVAILABLE
    assert student.balance_due == Decimal("0.00")
    assert library.repo.active_loans_of(student.reader_id) == []


def test_late_return_adds_fine_to_balance(library: LibraryService, clock: FixedClock,
                                          student: Reader, copy: Copy) -> None:
    library.borrow(student.reader_id, copy.copy_id)
    clock.advance(33)
    loan = library.return_copy(copy.copy_id)
    assert loan.fine == Decimal("1.50")
    assert student.balance_due == Decimal("1.50")


def test_fines_from_several_loans_accumulate(library: LibraryService, clock: FixedClock,
                                             student: Reader, copy: Copy) -> None:
    library.borrow(student.reader_id, copy.copy_id)
    clock.advance(40)
    library.return_copy(copy.copy_id)  # 10 dni → 5.00
    library.borrow(student.reader_id, copy.copy_id)
    clock.advance(31)
    library.return_copy(copy.copy_id)  # 1 dzień → 0.50
    assert student.balance_due == Decimal("5.50")


def test_returning_copy_that_is_not_on_loan_fails(library: LibraryService, student: Reader,
                                                  copy: Copy) -> None:
    with pytest.raises(InvalidOperationError, match="nie jest wypożyczony"):
        library.return_copy(copy.copy_id)
    library.borrow(student.reader_id, copy.copy_id)
    library.return_copy(copy.copy_id)
    before = snapshot(library)
    with pytest.raises(InvalidOperationError):  # podwójny zwrot
        library.return_copy(copy.copy_id)
    assert snapshot(library) == before


def test_return_of_unknown_copy(library: LibraryService) -> None:
    with pytest.raises(NotFoundError):
        library.return_copy("EGZ-404")


def test_return_with_queue_holds_copy_and_notifies(library: LibraryService, clock: FixedClock,
                                                   student: Reader, employee: Reader,
                                                   book: Book, copy: Copy) -> None:
    notifier = Mock(spec=Notifier)
    library.notifier = notifier
    library.borrow(student.reader_id, copy.copy_id)
    reservation = library.reserve(employee.reader_id, book.isbn)
    clock.advance(10)
    library.return_copy(copy.copy_id)

    assert copy.status is CopyStatus.ON_HOLD
    assert reservation.status is ReservationStatus.READY
    assert reservation.copy_id == copy.copy_id
    assert reservation.pickup_deadline == START.replace(day=16)  # 13.03 + 3 dni
    notifier.notify.assert_called_once()
    recipient, message = notifier.notify.call_args.args
    assert recipient == employee.reader_id
    assert "Czysty kod" in message and "2025-03-16" in message


def test_notification_failure_does_not_break_return(library: LibraryService, student: Reader,
                                                    employee: Reader, book: Book, copy: Copy,
                                                    caplog: pytest.LogCaptureFixture) -> None:
    """WJ-03: awaria kanału powiadomień nie może przerwać zwrotu."""
    library.notifier = Mock(spec=Notifier, **{"notify.side_effect": RuntimeError("SMTP down")})
    library.borrow(student.reader_id, copy.copy_id)
    library.reserve(employee.reader_id, book.isbn)
    with caplog.at_level(logging.ERROR):
        loan = library.return_copy(copy.copy_id)
    assert not loan.is_active
    assert copy.status is CopyStatus.ON_HOLD
    assert "Nie udało się wysłać powiadomienia" in caplog.text


# --------------------------------------------------------------- RB-08 wpłaty
@pytest.fixture
def indebted(library: LibraryService, student: Reader) -> Reader:
    student.balance_due = Decimal("12.00")
    return student


def test_partial_payment(library: LibraryService, indebted: Reader) -> None:
    assert library.pay_fine(indebted.reader_id, "2,50") == Decimal("9.50")
    assert indebted.balance_due == Decimal("9.50")


def test_payment_below_threshold_unblocks_account(library: LibraryService,
                                                  indebted: Reader) -> None:
    assert library.is_blocked(indebted.reader_id)
    library.pay_fine(indebted.reader_id, Decimal("2.01"))  # 9.99 < 10.00
    assert not library.is_blocked(indebted.reader_id)


def test_full_payment_clears_balance(library: LibraryService, indebted: Reader) -> None:
    assert library.pay_fine(indebted.reader_id, "12.00") == Decimal("0.00")


@pytest.mark.parametrize(
    ("amount", "message"),
    [("0", "większa od zera"), ("-1.00", "większa od zera"), ("12.01", "przekracza"),
     ("1.001", "dwa miejsca"), (1.5, "float")],
)
def test_invalid_payment_is_rejected_without_changes(library: LibraryService, indebted: Reader,
                                                     amount: object, message: str) -> None:
    before = snapshot(library)
    with pytest.raises(InvalidPaymentError, match=message):
        library.pay_fine(indebted.reader_id, amount)
    assert snapshot(library) == before


def test_payment_when_nothing_is_due(library: LibraryService, student: Reader) -> None:
    with pytest.raises(InvalidPaymentError, match="przekracza zadłużenie 0.00"):
        library.pay_fine(student.reader_id, "0.01")
