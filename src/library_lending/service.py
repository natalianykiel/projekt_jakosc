"""Serwis aplikacyjny — operacje wykonywane przez bibliotekarza.

Zasada atomowości (RB-10): każda operacja najpierw sprawdza wszystkie warunki,
a dopiero potem zmienia stan. Odrzucona operacja zgłasza wyjątek ``LibraryError``
i nie zostawia żadnych częściowych zmian.
"""

from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal
from typing import List, Optional, Set, Union

from library_lending.clock import Clock, SystemClock
from library_lending.errors import (
    CopyNotAvailableError,
    InvalidOperationError,
    InvalidPaymentError,
    LoanLimitExceededError,
    ReaderBlockedError,
    RenewalNotAllowedError,
    ReservationNotAllowedError,
    ValidationError,
)
from library_lending.isbn import normalize_isbn
from library_lending.models import (
    Book,
    Copy,
    CopyStatus,
    Loan,
    Reader,
    ReaderType,
    Reservation,
    ReservationStatus,
)
from library_lending.money import ZERO, parse_money, to_money
from library_lending.notifications import InMemoryNotifier, Notifier
from library_lending.policy import LendingPolicy
from library_lending.repository import InMemoryRepository

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 200


def _require_text(value: object, field_name: str) -> str:
    """RB-09: pole tekstowe musi być niepustym napisem o rozsądnej długości."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Pole „{field_name}” nie może być puste.")
    cleaned = value.strip()
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise ValidationError(f"Pole „{field_name}” może mieć najwyżej {MAX_TEXT_LENGTH} znaków.")
    return cleaned


class LibraryService:
    """Fasada udostępniająca wszystkie operacje systemu wypożyczeń."""

    def __init__(
        self,
        repository: Optional[InMemoryRepository] = None,
        policy: Optional[LendingPolicy] = None,
        clock: Optional[Clock] = None,
        notifier: Optional[Notifier] = None,
    ) -> None:
        self.repo = repository if repository is not None else InMemoryRepository()
        self.policy = policy if policy is not None else LendingPolicy()
        self.clock: Clock = clock if clock is not None else SystemClock()
        self.notifier: Notifier = notifier if notifier is not None else InMemoryNotifier()

    def _today(self) -> dt.date:
        return self.clock.today()

    # ================================================================ katalog
    def add_book(self, isbn: str, title: str, author: str) -> Book:
        """Dodaje tytuł do katalogu (RB-09: walidacja ISBN i pól tekstowych)."""
        code = normalize_isbn(isbn)
        book = Book(code, _require_text(title, "tytuł"), _require_text(author, "autor"))
        if code in self.repo.books:
            raise ValidationError(f"Tytuł o numerze ISBN {code} już jest w katalogu.")
        self.repo.add_book(book)
        return book

    def add_copy(self, isbn: str) -> Copy:
        """Dodaje egzemplarz; jeśli ktoś czeka na tytuł, egzemplarz trafia do niego (RB-07)."""
        code = normalize_isbn(isbn)
        self.repo.get_book(code)
        copy = Copy(self.repo.next_id("EGZ"), code)
        self.repo.add_copy(copy)
        self._shelve_or_hold(copy)
        return copy

    def register_reader(self, name: str, reader_type: ReaderType) -> Reader:
        """Rejestruje nowego czytelnika."""
        cleaned = _require_text(name, "imię i nazwisko")
        if not isinstance(reader_type, ReaderType):
            raise ValidationError("Nieznana kategoria czytelnika.")
        reader = Reader(self.repo.next_id("CZ"), cleaned, reader_type)
        self.repo.add_reader(reader)
        return reader

    # =========================================================== stan konta
    def block_reasons(self, reader_id: str) -> List[str]:
        """RB-03: lista powodów blokady konta (pusta = konto aktywne)."""
        reader = self.repo.get_reader(reader_id)
        reasons: List[str] = []
        if self.policy.blocks_account(reader.balance_due):
            reasons.append(
                f"nieopłacone kary {reader.balance_due} zł "
                f"(próg blokady {self.policy.block_threshold} zł)"
            )
        today = self._today()
        overdue = [loan.copy_id for loan in self.repo.active_loans_of(reader_id)
                   if loan.is_overdue(today)]
        if overdue:
            reasons.append("przetrzymane egzemplarze: " + ", ".join(overdue))
        return reasons

    def is_blocked(self, reader_id: str) -> bool:
        """Czy czytelnik ma zablokowane konto."""
        return bool(self.block_reasons(reader_id))

    def _ensure_not_blocked(self, reader_id: str) -> None:
        reasons = self.block_reasons(reader_id)
        if reasons:
            raise ReaderBlockedError(f"Konto czytelnika jest zablokowane: {'; '.join(reasons)}.")

    def overdue_loans(self) -> List[Loan]:
        """Raport dla bibliotekarza: przeterminowane wypożyczenia od najstarszego terminu."""
        today = self._today()
        overdue = [loan for loan in self.repo.active_loans() if loan.is_overdue(today)]
        return sorted(overdue, key=lambda loan: (loan.due_date, loan.loan_id))

    # ========================================================== wypożyczenia
    def borrow(self, reader_id: str, copy_id: str) -> Loan:
        """Wypożycza egzemplarz (RB-01, RB-02, RB-03, RB-07)."""
        reader = self.repo.get_reader(reader_id)
        copy = self.repo.get_copy(copy_id)
        self._ensure_not_blocked(reader_id)
        self._ensure_loan_limit(reader)
        if copy.isbn in self._borrowed_isbns(reader_id):
            raise CopyNotAvailableError("Czytelnik ma już wypożyczony egzemplarz tego tytułu.")
        reservation = self._reservation_released_by_borrow(copy, reader_id)

        today = self._today()
        loan = Loan(
            loan_id=self.repo.next_id("WYP"),
            copy_id=copy.copy_id,
            reader_id=reader_id,
            loan_date=today,
            due_date=self.policy.due_date(reader.reader_type, today),
        )
        self.repo.add_loan(loan)
        copy.status = CopyStatus.ON_LOAN
        if reservation is not None:
            reservation.status = ReservationStatus.FULFILLED
        return loan

    def _ensure_loan_limit(self, reader: Reader) -> None:
        limit = self.policy.max_active_loans(reader.reader_type)
        if len(self.repo.active_loans_of(reader.reader_id)) >= limit:
            raise LoanLimitExceededError(
                f"Czytelnik osiągnął limit {limit} jednoczesnych wypożyczeń "
                f"({reader.reader_type.value})."
            )

    def _borrowed_isbns(self, reader_id: str) -> Set[str]:
        return {self.repo.get_copy(loan.copy_id).isbn
                for loan in self.repo.active_loans_of(reader_id)}

    def _reservation_released_by_borrow(
        self, copy: Copy, reader_id: str
    ) -> Optional[Reservation]:
        """Sprawdza, czy egzemplarz można wydać; zwraca rezerwację, którą wypożyczenie realizuje."""
        if copy.status is CopyStatus.ON_LOAN:
            raise CopyNotAvailableError(f"Egzemplarz {copy.copy_id} jest już wypożyczony.")
        if copy.status is CopyStatus.ON_HOLD:
            return self._own_hold(copy, reader_id)
        for reservation in self.repo.active_reservations_of(reader_id):
            if reservation.isbn == copy.isbn and reservation.status is ReservationStatus.READY:
                raise CopyNotAvailableError(
                    f"Dla czytelnika odłożono egzemplarz {reservation.copy_id} tego tytułu — "
                    "należy wydać właśnie ten egzemplarz."
                )
        return None

    def _own_hold(self, copy: Copy, reader_id: str) -> Reservation:
        """Rezerwacja czytelnika, dla której odłożono egzemplarz (jeśli wciąż ważna)."""
        reservation = self.repo.ready_reservation_for_copy(copy.copy_id)
        if reservation.reader_id != reader_id:
            raise CopyNotAvailableError(
                f"Egzemplarz {copy.copy_id} jest odłożony dla innego czytelnika."
            )
        if reservation.is_pickup_expired(self._today()):
            raise CopyNotAvailableError(
                f"Termin odbioru egzemplarza {copy.copy_id} minął {reservation.pickup_deadline}."
            )
        return reservation

    def return_copy(self, copy_id: str) -> Loan:
        """Przyjmuje zwrot, nalicza karę (RB-04) i obsługuje kolejkę rezerwacji (RB-07)."""
        copy = self.repo.get_copy(copy_id)
        loan = self.repo.active_loan_for_copy(copy_id)
        if loan is None:
            raise InvalidOperationError(f"Egzemplarz {copy_id} nie jest wypożyczony.")
        reader = self.repo.get_reader(loan.reader_id)

        today = self._today()
        loan.fine = self.policy.calculate_fine(loan.due_date, today)
        loan.returned_on = today
        reader.balance_due = to_money(reader.balance_due + loan.fine)
        self.repo.close_loan(loan)
        self._shelve_or_hold(copy)
        return loan

    def renew(self, loan_id: str) -> Loan:
        """Przedłuża wypożyczenie o kolejny okres (RB-05)."""
        loan = self.repo.get_loan(loan_id)
        if not loan.is_active:
            raise RenewalNotAllowedError(f"Wypożyczenie {loan_id} zostało już zakończone.")
        if loan.is_overdue(self._today()):
            raise RenewalNotAllowedError(
                f"Wypożyczenie {loan_id} jest przeterminowane — egzemplarz trzeba zwrócić."
            )
        if loan.renewals >= self.policy.max_renewals:
            raise RenewalNotAllowedError(
                f"Wykorzystano limit przedłużeń ({self.policy.max_renewals})."
            )
        isbn = self.repo.get_copy(loan.copy_id).isbn
        if self.repo.first_waiting_reservation(isbn) is not None:
            raise RenewalNotAllowedError("Na ten tytuł czekają inni czytelnicy.")
        self._ensure_not_blocked(loan.reader_id)

        loan.due_date += dt.timedelta(days=self.policy.renewal_days)
        loan.renewals += 1
        return loan

    # ============================================================ rezerwacje
    def reserve(self, reader_id: str, isbn: str) -> Reservation:
        """Dopisuje czytelnika do kolejki oczekujących na tytuł (RB-06)."""
        self.repo.get_reader(reader_id)
        code = normalize_isbn(isbn)
        self.repo.get_book(code)
        self._ensure_not_blocked(reader_id)
        self._ensure_can_reserve(reader_id, code)

        reservation = Reservation(self.repo.next_id("REZ"), code, reader_id, self._today())
        self.repo.add_reservation(reservation)
        return reservation

    def _ensure_can_reserve(self, reader_id: str, isbn: str) -> None:
        if self.repo.available_copies(isbn):
            raise ReservationNotAllowedError(
                "Tytuł jest dostępny na półce — można go od razu wypożyczyć."
            )
        active = self.repo.active_reservations_of(reader_id)
        if any(reservation.isbn == isbn for reservation in active):
            raise ReservationNotAllowedError("Czytelnik ma już aktywną rezerwację tego tytułu.")
        if len(active) >= self.policy.max_active_reservations:
            raise ReservationNotAllowedError(
                f"Osiągnięto limit {self.policy.max_active_reservations} aktywnych rezerwacji."
            )
        if isbn in self._borrowed_isbns(reader_id):
            raise ReservationNotAllowedError("Czytelnik ma już wypożyczony egzemplarz tego tytułu.")

    def queue_position(self, reservation_id: str) -> int:
        """Pozycja oczekującej rezerwacji w kolejce (1 = pierwsza)."""
        reservation = self.repo.get_reservation(reservation_id)
        if reservation.status is not ReservationStatus.WAITING:
            raise InvalidOperationError(
                f"Rezerwacja {reservation_id} nie czeka w kolejce ({reservation.status.value})."
            )
        queue = self.repo.waiting_reservations(reservation.isbn)
        return queue.index(reservation) + 1

    def cancel_reservation(self, reservation_id: str) -> Reservation:
        """Anuluje rezerwację; odłożony egzemplarz przechodzi do kolejnej osoby."""
        reservation = self.repo.get_reservation(reservation_id)
        if not reservation.is_active:
            raise InvalidOperationError(
                f"Nie można anulować rezerwacji w stanie „{reservation.status.value}”."
            )
        held: Optional[Copy] = None
        if reservation.status is ReservationStatus.READY:
            held = self.repo.held_copy(reservation)
        reservation.status = ReservationStatus.CANCELLED
        if held is not None:
            self._shelve_or_hold(held)
        return reservation

    def expire_uncollected_holds(self) -> List[Reservation]:
        """Zadanie dzienne: wygasza nieodebrane rezerwacje i przekazuje egzemplarze dalej."""
        today = self._today()
        expired = [reservation for reservation in self.repo.reservations.values()
                   if reservation.is_pickup_expired(today)]
        for reservation in expired:
            copy = self.repo.held_copy(reservation)
            reservation.status = ReservationStatus.EXPIRED
            self._notify(
                reservation.reader_id,
                f"Rezerwacja {reservation.reservation_id} wygasła — egzemplarz nie został "
                f"odebrany do {reservation.pickup_deadline}.",
            )
            self._shelve_or_hold(copy)
        return expired

    def _shelve_or_hold(self, copy: Copy) -> None:
        """Odkłada egzemplarz dla pierwszej osoby z kolejki albo odstawia go na półkę."""
        reservation = self.repo.first_waiting_reservation(copy.isbn)
        if reservation is None:
            copy.status = CopyStatus.AVAILABLE
            return
        deadline = self._today() + dt.timedelta(days=self.policy.pickup_days)
        copy.status = CopyStatus.ON_HOLD
        reservation.status = ReservationStatus.READY
        reservation.copy_id = copy.copy_id
        reservation.pickup_deadline = deadline
        title = self.repo.get_book(copy.isbn).title
        self._notify(
            reservation.reader_id,
            f"Egzemplarz {copy.copy_id} („{title}”) czeka na odbiór do {deadline}.",
        )

    def _notify(self, reader_id: str, message: str) -> None:
        """Awaria kanału powiadomień nie może cofnąć zwrotu ani rezerwacji (WJ-03)."""
        try:
            self.notifier.notify(reader_id, message)
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Nie udało się wysłać powiadomienia do czytelnika %s.", reader_id)

    # ================================================================ płatności
    def pay_fine(self, reader_id: str, amount: Union[Decimal, str]) -> Decimal:
        """Przyjmuje wpłatę na poczet kar (RB-08); zwraca pozostałe zadłużenie."""
        reader = self.repo.get_reader(reader_id)
        value = parse_money(amount)
        if value <= ZERO:
            raise InvalidPaymentError("Kwota wpłaty musi być większa od zera.")
        if value > reader.balance_due:
            raise InvalidPaymentError(
                f"Wpłata {value} zł przekracza zadłużenie {reader.balance_due} zł."
            )
        reader.balance_due = to_money(reader.balance_due - value)
        return reader.balance_due
