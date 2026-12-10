"""Testy integracyjne rezerwacji (RB-06, RB-07).

Technika: testowanie przejść stanów rezerwacji
WAITING → READY → FULFILLED / CANCELLED / EXPIRED.
"""

from __future__ import annotations

from typing import List

import pytest

from library_lending.clock import FixedClock
from library_lending.errors import (
    CopyNotAvailableError,
    InvalidOperationError,
    NotFoundError,
    ReaderBlockedError,
    ReservationNotAllowedError,
)
from library_lending.models import Book, Copy, CopyStatus, Reader, ReaderType, ReservationStatus
from library_lending.notifications import InMemoryNotifier
from library_lending.service import LibraryService

from helpers import START, isbn_for, snapshot

pytestmark = pytest.mark.integration


@pytest.fixture
def lent_copy(library: LibraryService, student: Reader, copy: Copy) -> Copy:
    """Jedyny egzemplarz tytułu jest wypożyczony przez studentkę."""
    library.borrow(student.reader_id, copy.copy_id)
    return copy


@pytest.fixture
def others(library: LibraryService) -> List[Reader]:
    return [library.register_reader(f"Czytelnik {n}", ReaderType.EMPLOYEE) for n in range(3)]


def test_reserve_when_no_copy_available(library: LibraryService, book: Book, lent_copy: Copy,
                                        employee: Reader) -> None:
    reservation = library.reserve(employee.reader_id, book.isbn)
    assert reservation.status is ReservationStatus.WAITING
    assert (reservation.reservation_id, reservation.created_on) == ("REZ-1", START)
    assert library.queue_position(reservation.reservation_id) == 1


def test_reserve_title_without_any_copies(library: LibraryService, employee: Reader) -> None:
    book = library.add_book(isbn_for(7), "Nowość", "Autor")
    assert library.reserve(employee.reader_id, book.isbn).status is ReservationStatus.WAITING


def test_queue_is_fifo(library: LibraryService, book: Book, lent_copy: Copy,
                       others: List[Reader]) -> None:
    reservations = [library.reserve(reader.reader_id, book.isbn) for reader in others]
    assert [library.queue_position(r.reservation_id) for r in reservations] == [1, 2, 3]
    library.cancel_reservation(reservations[0].reservation_id)
    assert library.queue_position(reservations[2].reservation_id) == 2


def test_reserve_refused_when_copy_on_shelf(library: LibraryService, book: Book, copy: Copy,
                                            employee: Reader) -> None:
    with pytest.raises(ReservationNotAllowedError, match="dostępny na półce"):
        library.reserve(employee.reader_id, book.isbn)


def test_duplicate_reservation_refused(library: LibraryService, book: Book, lent_copy: Copy,
                                       employee: Reader) -> None:
    library.reserve(employee.reader_id, book.isbn)
    with pytest.raises(ReservationNotAllowedError, match="już aktywną rezerwację"):
        library.reserve(employee.reader_id, book.isbn)


def test_cannot_reserve_title_you_are_holding(library: LibraryService, book: Book,
                                              lent_copy: Copy, student: Reader) -> None:
    with pytest.raises(ReservationNotAllowedError, match="wypożyczony egzemplarz"):
        library.reserve(student.reader_id, book.isbn)


def test_reservation_limit_boundary(library: LibraryService, employee: Reader,
                                    student: Reader) -> None:
    books = [library.add_book(isbn_for(200 + n), f"T{n}", "A") for n in range(4)]
    for book in books[:3]:  # 3 rezerwacje — dozwolone
        library.reserve(employee.reader_id, book.isbn)
    before = snapshot(library)
    with pytest.raises(ReservationNotAllowedError, match="limit 3"):
        library.reserve(employee.reader_id, books[3].isbn)
    assert snapshot(library) == before


def test_blocked_reader_cannot_reserve(library: LibraryService, book: Book, lent_copy: Copy,
                                       clock: FixedClock, student: Reader) -> None:
    other = library.add_book(isbn_for(8), "Inny", "A")
    clock.advance(31)
    with pytest.raises(ReaderBlockedError):
        library.reserve(student.reader_id, other.isbn)


def test_reserve_unknown_book_or_reader(library: LibraryService, employee: Reader,
                                        book: Book) -> None:
    with pytest.raises(NotFoundError):
        library.reserve(employee.reader_id, isbn_for(404))
    with pytest.raises(NotFoundError):
        library.reserve("CZ-404", book.isbn)


# ------------------------------------------------------------ odbiór (READY)
@pytest.fixture
def ready(library: LibraryService, book: Book, lent_copy: Copy, others: List[Reader]
          ) -> List[Reader]:
    """Dwie osoby w kolejce; egzemplarz zwrócony i odłożony dla pierwszej."""
    library.reserve(others[0].reader_id, book.isbn)
    library.reserve(others[1].reader_id, book.isbn)
    library.return_copy(lent_copy.copy_id)
    return others[:2]


def test_only_first_in_queue_can_collect(library: LibraryService, lent_copy: Copy,
                                         ready: List[Reader], student: Reader) -> None:
    first, second = ready
    for reader in (second, student):
        with pytest.raises(CopyNotAvailableError, match="innego czytelnika"):
            library.borrow(reader.reader_id, lent_copy.copy_id)
    loan = library.borrow(first.reader_id, lent_copy.copy_id)
    assert loan.is_active
    assert library.repo.reservations["REZ-1"].status is ReservationStatus.FULFILLED
    assert library.repo.reservations["REZ-2"].status is ReservationStatus.WAITING


def test_reader_with_hold_must_take_the_held_copy(library: LibraryService, book: Book,
                                                  lent_copy: Copy, ready: List[Reader]) -> None:
    extra = library.add_copy(book.isbn)  # trafia do drugiej osoby w kolejce
    assert extra.status is CopyStatus.ON_HOLD
    library.cancel_reservation("REZ-2")  # extra wraca na półkę
    assert extra.status is CopyStatus.AVAILABLE
    with pytest.raises(CopyNotAvailableError, match="odłożono egzemplarz EGZ-1"):
        library.borrow(ready[0].reader_id, extra.copy_id)


def test_collecting_after_deadline_is_refused(library: LibraryService, clock: FixedClock,
                                              lent_copy: Copy, ready: List[Reader]) -> None:
    clock.advance(3)  # ostatni dzień odbioru
    assert library.expire_uncollected_holds() == []
    clock.advance(1)  # termin minął, ale zadanie dzienne jeszcze nie działało
    with pytest.raises(CopyNotAvailableError, match="Termin odbioru"):
        library.borrow(ready[0].reader_id, lent_copy.copy_id)


def test_expired_hold_passes_copy_to_next_reader(library: LibraryService, clock: FixedClock,
                                                 notifier: InMemoryNotifier, lent_copy: Copy,
                                                 ready: List[Reader]) -> None:
    first, second = ready
    clock.advance(4)
    expired = library.expire_uncollected_holds()
    assert [r.reservation_id for r in expired] == ["REZ-1"]
    assert expired[0].status is ReservationStatus.EXPIRED
    assert "wygasła" in notifier.messages_for(first.reader_id)[-1]
    assert "czeka na odbiór" in notifier.messages_for(second.reader_id)[-1]
    assert library.borrow(second.reader_id, lent_copy.copy_id).is_active


def test_expired_hold_without_queue_returns_copy_to_shelf(library: LibraryService,
                                                          clock: FixedClock, lent_copy: Copy,
                                                          ready: List[Reader]) -> None:
    library.cancel_reservation("REZ-2")
    clock.advance(4)
    library.expire_uncollected_holds()
    assert lent_copy.status is CopyStatus.AVAILABLE


def test_cancel_ready_reservation_passes_copy_on(library: LibraryService, lent_copy: Copy,
                                                 ready: List[Reader]) -> None:
    cancelled = library.cancel_reservation("REZ-1")
    assert cancelled.status is ReservationStatus.CANCELLED
    assert library.repo.reservations["REZ-2"].status is ReservationStatus.READY
    assert library.repo.reservations["REZ-2"].copy_id == lent_copy.copy_id


def test_cancel_inactive_reservation_fails(library: LibraryService, ready: List[Reader]) -> None:
    library.cancel_reservation("REZ-2")
    with pytest.raises(InvalidOperationError, match="anulowana"):
        library.cancel_reservation("REZ-2")


def test_queue_position_only_for_waiting(library: LibraryService, ready: List[Reader]) -> None:
    assert library.queue_position("REZ-2") == 1
    with pytest.raises(InvalidOperationError, match="nie czeka w kolejce"):
        library.queue_position("REZ-1")


def test_new_copy_goes_to_waiting_reader(library: LibraryService, book: Book, lent_copy: Copy,
                                         employee: Reader) -> None:
    reservation = library.reserve(employee.reader_id, book.isbn)
    new_copy = library.add_copy(book.isbn)
    assert new_copy.status is CopyStatus.ON_HOLD
    assert reservation.status is ReservationStatus.READY


def test_reservation_of_other_title_does_not_prevent_borrowing(library: LibraryService,
                                                               book: Book, lent_copy: Copy,
                                                               employee: Reader) -> None:
    library.reserve(employee.reader_id, book.isbn)
    other = library.add_copy(library.add_book(isbn_for(9), "Inny tytuł", "A").isbn)
    assert library.borrow(employee.reader_id, other.copy_id).is_active


def test_hold_of_other_title_does_not_prevent_borrowing(library: LibraryService, lent_copy: Copy,
                                                        ready: List[Reader]) -> None:
    other = library.add_copy(library.add_book(isbn_for(10), "Inny tytuł", "A").isbn)
    assert library.borrow(ready[0].reader_id, other.copy_id).is_active
