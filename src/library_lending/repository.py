"""Repozytorium danych w pamięci.

Oprócz słowników z obiektami utrzymuje indeksy (aktywne wypożyczenie egzemplarza,
aktywne wypożyczenia czytelnika, egzemplarze tytułu), aby typowe operacje miały
stały koszt niezależny od wielkości katalogu (wymaganie WJ-05 — wydajność).
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Set, TypeVar

from library_lending.errors import InvalidOperationError, NotFoundError
from library_lending.models import (
    Book,
    Copy,
    CopyStatus,
    Loan,
    Reader,
    Reservation,
    ReservationStatus,
)

T = TypeVar("T")


def _sequence_number(identifier: str) -> int:
    """Zwraca numer porządkowy z identyfikatora w formacie ``PREFIKS-n``."""
    return int(identifier.rsplit("-", 1)[1])


class InMemoryRepository:
    """Przechowuje stan biblioteki w słownikach."""

    def __init__(self) -> None:
        self.books: Dict[str, Book] = {}
        self.copies: Dict[str, Copy] = {}
        self.readers: Dict[str, Reader] = {}
        self.loans: Dict[str, Loan] = {}
        self.reservations: Dict[str, Reservation] = {}
        self._copies_by_isbn: Dict[str, List[str]] = {}
        self._active_loan_by_copy: Dict[str, str] = {}
        self._active_loans_by_reader: Dict[str, Set[str]] = {}
        self._sequences: Dict[str, int] = {}

    # ------------------------------------------------------------ identyfikatory
    def next_id(self, prefix: str) -> str:
        """Generuje kolejny identyfikator, np. ``WYP-7``."""
        number = self._sequences.get(prefix, 0) + 1
        self._sequences[prefix] = number
        return f"{prefix}-{number}"

    # ------------------------------------------------------------------ zapis
    def add_book(self, book: Book) -> None:
        """Dodaje tytuł do katalogu."""
        self.books[book.isbn] = book

    def add_copy(self, copy: Copy) -> None:
        """Dodaje egzemplarz i aktualizuje indeks egzemplarzy tytułu."""
        self.copies[copy.copy_id] = copy
        self._copies_by_isbn.setdefault(copy.isbn, []).append(copy.copy_id)

    def add_reader(self, reader: Reader) -> None:
        """Rejestruje czytelnika."""
        self.readers[reader.reader_id] = reader

    def add_loan(self, loan: Loan) -> None:
        """Zapisuje nowe (aktywne) wypożyczenie i aktualizuje indeksy."""
        self.loans[loan.loan_id] = loan
        self._active_loan_by_copy[loan.copy_id] = loan.loan_id
        self._active_loans_by_reader.setdefault(loan.reader_id, set()).add(loan.loan_id)

    def close_loan(self, loan: Loan) -> None:
        """Usuwa zakończone wypożyczenie z indeksów aktywnych wypożyczeń."""
        self._active_loan_by_copy.pop(loan.copy_id, None)
        self._active_loans_by_reader.get(loan.reader_id, set()).discard(loan.loan_id)

    def add_reservation(self, reservation: Reservation) -> None:
        """Dodaje rezerwację na koniec kolejki (słownik zachowuje kolejność wstawiania)."""
        self.reservations[reservation.reservation_id] = reservation

    # ------------------------------------------------------------------ odczyt
    @staticmethod
    def _get(collection: Mapping[str, T], key: str, label: str) -> T:
        try:
            return collection[key]
        except KeyError:
            raise NotFoundError(f"Nie znaleziono {label} o identyfikatorze {key!r}.") from None

    def get_book(self, isbn: str) -> Book:
        """Zwraca tytuł albo zgłasza ``NotFoundError``."""
        return self._get(self.books, isbn, "książki")

    def get_copy(self, copy_id: str) -> Copy:
        """Zwraca egzemplarz albo zgłasza ``NotFoundError``."""
        return self._get(self.copies, copy_id, "egzemplarza")

    def get_reader(self, reader_id: str) -> Reader:
        """Zwraca czytelnika albo zgłasza ``NotFoundError``."""
        return self._get(self.readers, reader_id, "czytelnika")

    def get_loan(self, loan_id: str) -> Loan:
        """Zwraca wypożyczenie albo zgłasza ``NotFoundError``."""
        return self._get(self.loans, loan_id, "wypożyczenia")

    def get_reservation(self, reservation_id: str) -> Reservation:
        """Zwraca rezerwację albo zgłasza ``NotFoundError``."""
        return self._get(self.reservations, reservation_id, "rezerwacji")

    def copies_of(self, isbn: str) -> List[Copy]:
        """Wszystkie egzemplarze danego tytułu."""
        return [self.copies[copy_id] for copy_id in self._copies_by_isbn.get(isbn, [])]

    def available_copies(self, isbn: str) -> List[Copy]:
        """Egzemplarze tytułu dostępne na półce."""
        return [copy for copy in self.copies_of(isbn) if copy.status is CopyStatus.AVAILABLE]

    def active_loan_for_copy(self, copy_id: str) -> Optional[Loan]:
        """Aktywne wypożyczenie egzemplarza albo ``None``."""
        loan_id = self._active_loan_by_copy.get(copy_id)
        return None if loan_id is None else self.loans[loan_id]

    def active_loans_of(self, reader_id: str) -> List[Loan]:
        """Aktywne wypożyczenia czytelnika w kolejności ich utworzenia."""
        loan_ids = sorted(self._active_loans_by_reader.get(reader_id, set()), key=_sequence_number)
        return [self.loans[loan_id] for loan_id in loan_ids]

    def active_loans(self) -> List[Loan]:
        """Wszystkie aktywne wypożyczenia."""
        return [self.loans[loan_id] for loan_id in self._active_loan_by_copy.values()]

    def active_reservations_of(self, reader_id: str) -> List[Reservation]:
        """Aktywne (oczekujące lub gotowe do odbioru) rezerwacje czytelnika."""
        return [
            reservation
            for reservation in self.reservations.values()
            if reservation.reader_id == reader_id and reservation.is_active
        ]

    def waiting_reservations(self, isbn: str) -> List[Reservation]:
        """Kolejka FIFO rezerwacji oczekujących na tytuł."""
        return [
            reservation
            for reservation in self.reservations.values()
            if reservation.isbn == isbn and reservation.status is ReservationStatus.WAITING
        ]

    def first_waiting_reservation(self, isbn: str) -> Optional[Reservation]:
        """Pierwsza osoba w kolejce albo ``None``."""
        queue = self.waiting_reservations(isbn)
        return queue[0] if queue else None

    def ready_reservation_for_copy(self, copy_id: str) -> Reservation:
        """Rezerwacja, dla której odłożono dany egzemplarz."""
        for reservation in self.reservations.values():
            if reservation.status is ReservationStatus.READY and reservation.copy_id == copy_id:
                return reservation
        raise NotFoundError(f"Egzemplarz {copy_id!r} nie jest odłożony dla żadnej rezerwacji.")

    def held_copy(self, reservation: Reservation) -> Copy:
        """Egzemplarz odłożony dla rezerwacji w stanie READY."""
        if reservation.status is not ReservationStatus.READY or reservation.copy_id is None:
            raise InvalidOperationError(
                f"Rezerwacja {reservation.reservation_id} nie ma odłożonego egzemplarza."
            )
        return self.get_copy(reservation.copy_id)
