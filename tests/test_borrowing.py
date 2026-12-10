"""Testy integracyjne wypożyczeń (RB-01, RB-02, RB-03, RB-10).

Techniki: tablica decyzyjna warunków wypożyczenia, wartości brzegowe limitów i progu blokady.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Callable, List

import pytest

from library_lending.clock import FixedClock
from library_lending.errors import (
    CopyNotAvailableError,
    LoanLimitExceededError,
    NotFoundError,
    ReaderBlockedError,
)
from library_lending.models import Copy, CopyStatus, Reader, ReaderType
from library_lending.service import LibraryService

from helpers import START, snapshot

pytestmark = pytest.mark.integration


def test_borrow_creates_loan_and_marks_copy(library: LibraryService, student: Reader,
                                            copy: Copy) -> None:
    loan = library.borrow(student.reader_id, copy.copy_id)
    assert loan.loan_id == "WYP-1"
    assert (loan.loan_date, loan.due_date) == (START, START + dt.timedelta(days=30))
    assert loan.is_active and loan.renewals == 0
    assert copy.status is CopyStatus.ON_LOAN
    assert library.repo.active_loan_for_copy(copy.copy_id) is loan
    assert library.repo.active_loans_of(student.reader_id) == [loan]


def test_employee_gets_60_days(library: LibraryService, employee: Reader, copy: Copy) -> None:
    loan = library.borrow(employee.reader_id, copy.copy_id)
    assert loan.due_date == START + dt.timedelta(days=60)


@pytest.mark.parametrize(("reader_type", "limit"), [(ReaderType.STUDENT, 5),
                                                    (ReaderType.EMPLOYEE, 10)])
def test_loan_limit_boundary(library: LibraryService,
                             make_copies: Callable[[int], List[Copy]],
                             reader_type: ReaderType, limit: int) -> None:
    reader = library.register_reader("Czytelnik", reader_type)
    copies = make_copies(limit + 1)
    for copy in copies[:limit]:  # limit-1 → limit: jeszcze dozwolone
        library.borrow(reader.reader_id, copy.copy_id)
    with pytest.raises(LoanLimitExceededError, match=f"limit {limit}"):
        library.borrow(reader.reader_id, copies[limit].copy_id)
    assert copies[limit].status is CopyStatus.AVAILABLE


def test_returning_one_book_frees_a_slot(library: LibraryService, student: Reader,
                                         make_copies: Callable[[int], List[Copy]]) -> None:
    copies = make_copies(6)
    for copy in copies[:5]:
        library.borrow(student.reader_id, copy.copy_id)
    library.return_copy(copies[0].copy_id)
    assert library.borrow(student.reader_id, copies[5].copy_id).is_active


def test_copy_already_on_loan_cannot_be_borrowed(library: LibraryService, student: Reader,
                                                 employee: Reader, copy: Copy) -> None:
    library.borrow(student.reader_id, copy.copy_id)
    with pytest.raises(CopyNotAvailableError, match="już wypożyczony"):
        library.borrow(employee.reader_id, copy.copy_id)


def test_second_copy_of_same_title_is_refused(library: LibraryService, student: Reader,
                                              copy: Copy) -> None:
    other = library.add_copy(copy.isbn)
    library.borrow(student.reader_id, copy.copy_id)
    with pytest.raises(CopyNotAvailableError, match="tego tytułu"):
        library.borrow(student.reader_id, other.copy_id)


@pytest.mark.parametrize(
    ("balance", "allowed"),
    [("9.99", True), ("10.00", False), ("10.01", False)],
)
def test_block_threshold_on_borrow(library: LibraryService, student: Reader, copy: Copy,
                                   balance: str, allowed: bool) -> None:
    student.balance_due = Decimal(balance)
    if allowed:
        assert library.borrow(student.reader_id, copy.copy_id).is_active
    else:
        with pytest.raises(ReaderBlockedError, match="nieopłacone kary"):
            library.borrow(student.reader_id, copy.copy_id)


def test_overdue_loan_blocks_new_borrowing(library: LibraryService, clock: FixedClock,
                                           student: Reader,
                                           make_copies: Callable[[int], List[Copy]]) -> None:
    first, second = make_copies(2)
    library.borrow(student.reader_id, first.copy_id)
    clock.advance(30)  # dzień terminu — jeszcze nie przetrzymana
    assert not library.is_blocked(student.reader_id)
    clock.advance(1)  # dzień po terminie
    assert library.block_reasons(student.reader_id) == [
        f"przetrzymane egzemplarze: {first.copy_id}"]
    with pytest.raises(ReaderBlockedError, match="przetrzymane"):
        library.borrow(student.reader_id, second.copy_id)


def test_block_reasons_lists_all_causes(library: LibraryService, clock: FixedClock,
                                        student: Reader, copy: Copy) -> None:
    library.borrow(student.reader_id, copy.copy_id)
    student.balance_due = Decimal("12.00")
    clock.advance(40)
    reasons = library.block_reasons(student.reader_id)
    assert len(reasons) == 2
    assert reasons[0] == "nieopłacone kary 12.00 zł (próg blokady 10.00 zł)"


@pytest.mark.parametrize(("reader_id", "copy_id"), [("CZ-404", "EGZ-1"), ("CZ-1", "EGZ-404")])
def test_borrow_with_unknown_ids(library: LibraryService, student: Reader, copy: Copy,
                                 reader_id: str, copy_id: str) -> None:
    with pytest.raises(NotFoundError):
        library.borrow(reader_id, copy_id)


def test_rejected_borrow_does_not_change_state(library: LibraryService, student: Reader,
                                               employee: Reader, copy: Copy) -> None:
    """RB-10: odrzucona operacja nie zostawia zmian (także licznika identyfikatorów)."""
    library.borrow(student.reader_id, copy.copy_id)
    before = snapshot(library)
    with pytest.raises(CopyNotAvailableError):
        library.borrow(employee.reader_id, copy.copy_id)
    assert snapshot(library) == before


def test_overdue_loans_report_is_sorted_by_due_date(library: LibraryService, clock: FixedClock,
                                                    student: Reader, employee: Reader,
                                                    make_copies: Callable[[int], List[Copy]]
                                                    ) -> None:
    first, second, third = make_copies(3)
    employee_loan = library.borrow(employee.reader_id, first.copy_id)  # termin +60
    clock.advance(5)
    student_loan = library.borrow(student.reader_id, second.copy_id)  # termin +35
    library.borrow(student.reader_id, third.copy_id)
    library.return_copy(third.copy_id)
    clock.advance(40)
    assert library.overdue_loans() == [student_loan]
    clock.advance(30)
    assert library.overdue_loans() == [student_loan, employee_loan]
