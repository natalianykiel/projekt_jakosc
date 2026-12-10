"""Testy integracyjne przedłużeń (RB-05) — tablica decyzyjna warunków przedłużenia."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from library_lending.clock import FixedClock
from library_lending.errors import NotFoundError, ReaderBlockedError, RenewalNotAllowedError
from library_lending.models import Book, Copy, Loan, Reader
from library_lending.service import LibraryService

from helpers import START, snapshot

pytestmark = pytest.mark.integration


@pytest.fixture
def loan(library: LibraryService, student: Reader, copy: Copy) -> Loan:
    return library.borrow(student.reader_id, copy.copy_id)


def test_renewal_extends_from_current_due_date(library: LibraryService, clock: FixedClock,
                                               loan: Loan) -> None:
    clock.advance(10)
    library.renew(loan.loan_id)
    assert loan.due_date == START + dt.timedelta(days=60)
    assert loan.renewals == 1


def test_renewal_limit_boundary(library: LibraryService, loan: Loan) -> None:
    library.renew(loan.loan_id)
    library.renew(loan.loan_id)  # 2. przedłużenie — jeszcze dozwolone
    before = snapshot(library)
    with pytest.raises(RenewalNotAllowedError, match=r"limit przedłużeń \(2\)"):
        library.renew(loan.loan_id)
    assert snapshot(library) == before
    assert loan.due_date == START + dt.timedelta(days=90)


def test_renewal_on_due_date_is_allowed(library: LibraryService, clock: FixedClock,
                                        loan: Loan) -> None:
    clock.advance(30)
    assert library.renew(loan.loan_id).renewals == 1


def test_overdue_loan_cannot_be_renewed(library: LibraryService, clock: FixedClock,
                                        loan: Loan) -> None:
    clock.advance(31)
    with pytest.raises(RenewalNotAllowedError, match="przeterminowane"):
        library.renew(loan.loan_id)


def test_renewal_refused_when_someone_waits(library: LibraryService, loan: Loan,
                                            employee: Reader, book: Book) -> None:
    library.reserve(employee.reader_id, book.isbn)
    with pytest.raises(RenewalNotAllowedError, match="czekają inni"):
        library.renew(loan.loan_id)


def test_renewal_refused_for_blocked_reader(library: LibraryService, loan: Loan,
                                            student: Reader) -> None:
    student.balance_due = Decimal("10.00")
    with pytest.raises(ReaderBlockedError):
        library.renew(loan.loan_id)


def test_finished_loan_cannot_be_renewed(library: LibraryService, loan: Loan,
                                         copy: Copy) -> None:
    library.return_copy(copy.copy_id)
    with pytest.raises(RenewalNotAllowedError, match="zakończone"):
        library.renew(loan.loan_id)


def test_unknown_loan(library: LibraryService) -> None:
    with pytest.raises(NotFoundError):
        library.renew("WYP-404")
