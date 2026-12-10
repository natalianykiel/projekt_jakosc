"""Testy integracyjne: katalog, czytelnicy, repozytorium, zegar (RB-09)."""

from __future__ import annotations

import datetime as dt
from typing import Optional

import pytest

from library_lending.clock import FixedClock, SystemClock
from library_lending.errors import InvalidOperationError, NotFoundError, ValidationError
from library_lending.models import Book, CopyStatus, ReaderType, Reservation, ReservationStatus
from library_lending.notifications import InMemoryNotifier
from library_lending.repository import InMemoryRepository
from library_lending.service import LibraryService

from helpers import START, isbn_for

pytestmark = pytest.mark.integration


def test_add_book_normalizes_isbn_and_trims_text(library: LibraryService) -> None:
    book = library.add_book("978-0-306-40615-7", "  Wzorce projektowe ", " E. Gamma ")
    assert book == Book("9780306406157", "Wzorce projektowe", "E. Gamma")
    assert library.repo.get_book("9780306406157") is book


@pytest.mark.parametrize(
    ("isbn", "title", "author", "message"),
    [
        ("123", "Tytuł", "Autor", "ISBN"),
        (isbn_for(1), "", "Autor", "tytuł"),
        (isbn_for(1), "   ", "Autor", "tytuł"),
        (isbn_for(1), "Tytuł", None, "autor"),
        (isbn_for(1), "x" * 201, "Autor", "200 znaków"),
    ],
)
def test_add_book_validates_input(library: LibraryService, isbn: str, title: str,
                                  author: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        library.add_book(isbn, title, author)
    assert not library.repo.books


def test_title_of_exactly_200_characters_is_accepted(library: LibraryService) -> None:
    assert len(library.add_book(isbn_for(1), "x" * 200, "Autor").title) == 200


def test_duplicate_isbn_is_rejected(library: LibraryService, book: Book) -> None:
    with pytest.raises(ValidationError, match="już jest w katalogu"):
        library.add_book(book.isbn, "Inny tytuł", "Inny autor")
    assert library.repo.get_book(book.isbn).title == "Czysty kod"


def test_add_copy_creates_available_copies_with_unique_ids(library: LibraryService,
                                                           book: Book) -> None:
    first = library.add_copy(book.isbn)
    second = library.add_copy(book.isbn)
    assert (first.copy_id, second.copy_id) == ("EGZ-1", "EGZ-2")
    assert {first.status, second.status} == {CopyStatus.AVAILABLE}
    assert library.repo.copies_of(book.isbn) == [first, second]


def test_add_copy_of_unknown_book_fails(library: LibraryService) -> None:
    with pytest.raises(NotFoundError, match="książki"):
        library.add_copy(isbn_for(999))
    assert not library.repo.copies


def test_register_reader(library: LibraryService) -> None:
    reader = library.register_reader("  Ewa Zielińska ", ReaderType.EMPLOYEE)
    assert reader.name == "Ewa Zielińska"
    assert reader.reader_id == "CZ-1"
    assert not library.is_blocked(reader.reader_id)


@pytest.mark.parametrize(("name", "reader_type"), [("", ReaderType.STUDENT), ("Ola", "student")])
def test_register_reader_validates_input(library: LibraryService, name: str,
                                         reader_type: ReaderType) -> None:
    with pytest.raises(ValidationError):
        library.register_reader(name, reader_type)
    assert not library.repo.readers


@pytest.mark.parametrize(
    ("getter", "label"),
    [
        ("get_book", "książki"),
        ("get_copy", "egzemplarza"),
        ("get_reader", "czytelnika"),
        ("get_loan", "wypożyczenia"),
        ("get_reservation", "rezerwacji"),
    ],
)
def test_repository_reports_missing_objects(getter: str, label: str) -> None:
    repository = InMemoryRepository()
    with pytest.raises(NotFoundError, match=f"Nie znaleziono {label} o identyfikatorze 'X-1'"):
        getattr(repository, getter)("X-1")


@pytest.mark.parametrize(
    ("status", "copy_id"),
    [(ReservationStatus.WAITING, None), (ReservationStatus.WAITING, "EGZ-1"),
     (ReservationStatus.READY, None)],
)
def test_repository_held_copy_requires_ready_reservation(status: ReservationStatus,
                                                         copy_id: Optional[str]) -> None:
    repository = InMemoryRepository()
    reservation = Reservation("REZ-1", isbn_for(1), "CZ-1", START, status=status,
                              copy_id=copy_id)
    with pytest.raises(InvalidOperationError, match="nie ma odłożonego egzemplarza"):
        repository.held_copy(reservation)


def test_repository_ready_reservation_lookup_fails_for_copy_not_on_hold() -> None:
    with pytest.raises(NotFoundError, match="nie jest odłożony"):
        InMemoryRepository().ready_reservation_for_copy("EGZ-1")


def test_identifiers_are_numbered_per_prefix() -> None:
    repository = InMemoryRepository()
    assert [repository.next_id("A"), repository.next_id("B"), repository.next_id("A")] == [
        "A-1", "B-1", "A-2"]


def test_fixed_clock_moves_only_forward() -> None:
    clock = FixedClock(START)
    clock.advance(0)
    clock.advance(31)
    assert clock.today() == dt.date(2025, 4, 3)
    with pytest.raises(ValueError):
        clock.advance(-1)


def test_system_clock_returns_today() -> None:
    assert SystemClock().today() == dt.date.today()


def test_service_has_sensible_defaults() -> None:
    service = LibraryService()
    assert isinstance(service.clock, SystemClock)
    assert isinstance(service.notifier, InMemoryNotifier)
    assert service.policy.max_renewals == 2


def test_in_memory_notifier_filters_by_reader() -> None:
    notifier = InMemoryNotifier()
    notifier.notify("CZ-1", "a")
    notifier.notify("CZ-2", "b")
    notifier.notify("CZ-1", "c")
    assert notifier.messages_for("CZ-1") == ["a", "c"]
