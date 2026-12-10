"""Testy oparte na własnościach (Hypothesis).

1. Własności funkcji czystych (kary, ISBN, kwoty) sprawdzane na setkach losowych danych.
2. Test stanowy: losowe sekwencje operacji bibliotekarza; po każdym kroku sprawdzane są
   niezmienniki I1–I6, a każda odrzucona operacja nie może zmienić stanu (RB-10).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any, Callable

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from library_lending.clock import FixedClock
from library_lending.errors import InvalidPaymentError, LibraryError
from library_lending.isbn import is_valid_isbn, isbn13_check_digit
from library_lending.models import CopyStatus, ReaderType, ReservationStatus
from library_lending.money import parse_money
from library_lending.policy import LendingPolicy
from library_lending.service import LibraryService

from helpers import START, isbn_for, snapshot

pytestmark = pytest.mark.property

POLICY = LendingPolicy()
dates = st.dates(min_value=dt.date(2000, 1, 1), max_value=dt.date(2100, 12, 31))


@given(due=dates, returned=dates)
def test_fine_is_never_negative_and_never_above_cap(due: dt.date, returned: dt.date) -> None:
    fine = POLICY.calculate_fine(due, returned)
    assert Decimal("0") <= fine <= POLICY.max_fine_per_loan
    assert fine == fine.quantize(Decimal("0.01"))


@given(due=dates, delay=st.integers(min_value=0, max_value=400))
def test_fine_is_monotonic_in_delay(due: dt.date, delay: int) -> None:
    returned = due + dt.timedelta(days=delay)
    later = returned + dt.timedelta(days=1)
    assert POLICY.calculate_fine(due, later) >= POLICY.calculate_fine(due, returned)


@given(due=dates, delay=st.integers(min_value=0, max_value=60))
def test_fine_is_linear_below_cap(due: dt.date, delay: int) -> None:
    returned = due + dt.timedelta(days=delay)
    assert POLICY.calculate_fine(due, returned) == POLICY.daily_fine * delay


@given(st.text(alphabet="0123456789", min_size=12, max_size=12))
def test_generated_isbn13_is_valid(first12: str) -> None:
    assert is_valid_isbn(first12 + isbn13_check_digit(first12))


@given(st.text(alphabet="0123456789", min_size=12, max_size=12),
       st.integers(min_value=0, max_value=12), st.integers(min_value=1, max_value=9))
def test_isbn13_detects_every_single_digit_error(first12: str, position: int, shift: int) -> None:
    code = first12 + isbn13_check_digit(first12)
    wrong_digit = str((int(code[position]) + shift) % 10)
    corrupted = code[:position] + wrong_digit + code[position + 1:]
    assert not is_valid_isbn(corrupted)


@given(st.text())
def test_isbn_validator_never_crashes(raw: str) -> None:
    assert is_valid_isbn(raw) in (True, False)


@given(st.one_of(st.text(), st.decimals(allow_nan=True, allow_infinity=True)))
def test_parse_money_returns_cents_or_raises_domain_error(raw: Any) -> None:
    try:
        value = parse_money(raw)
    except InvalidPaymentError:
        return
    assert value == value.quantize(Decimal("0.01"))


# ===================================================================== test stanowy
IDX = st.integers(min_value=0, max_value=30)


class LibraryMachine(RuleBasedStateMachine):
    """Losowe sekwencje operacji na małej bibliotece (3 tytuły, 4 czytelników)."""

    def __init__(self) -> None:
        super().__init__()
        self.clock = FixedClock(START)
        self.library = LibraryService(clock=self.clock)
        self.isbns = [self.library.add_book(isbn_for(n), f"T{n}", "A").isbn for n in range(3)]
        for isbn in self.isbns:
            self.library.add_copy(isbn)
        for n in range(4):
            reader_type = ReaderType.STUDENT if n % 2 == 0 else ReaderType.EMPLOYEE
            self.library.register_reader(f"R{n}", reader_type)

    # -------------------------------------------------------------- pomocnicze
    def _pick(self, collection: dict, index: int) -> str:  # type: ignore[type-arg]
        keys = list(collection)
        return keys[index % len(keys)] if keys else "BRAK-1"

    def _attempt(self, operation: Callable[..., Any], *args: Any) -> None:
        """Wykonuje operację; jeśli została odrzucona, stan musi pozostać bez zmian."""
        before = snapshot(self.library)
        try:
            operation(*args)
        except LibraryError:
            assert snapshot(self.library) == before, f"{operation.__name__}{args} zmieniła stan"

    # ----------------------------------------------------------------- reguły
    @rule(book=st.integers(min_value=0, max_value=2))
    def add_copy(self, book: int) -> None:
        self.library.add_copy(self.isbns[book])

    @rule(reader=IDX, copy=IDX)
    def borrow(self, reader: int, copy: int) -> None:
        self._attempt(self.library.borrow, self._pick(self.library.repo.readers, reader),
                      self._pick(self.library.repo.copies, copy))

    @rule(copy=IDX)
    def return_copy(self, copy: int) -> None:
        self._attempt(self.library.return_copy, self._pick(self.library.repo.copies, copy))

    @rule(loan=IDX)
    def renew(self, loan: int) -> None:
        self._attempt(self.library.renew, self._pick(self.library.repo.loans, loan))

    @rule(reader=IDX, book=st.integers(min_value=0, max_value=2))
    def reserve(self, reader: int, book: int) -> None:
        self._attempt(self.library.reserve, self._pick(self.library.repo.readers, reader),
                      self.isbns[book])

    @rule(reservation=IDX)
    def cancel(self, reservation: int) -> None:
        self._attempt(self.library.cancel_reservation,
                      self._pick(self.library.repo.reservations, reservation))

    @rule(reader=IDX, amount=st.decimals(min_value=-5, max_value=40, places=2))
    def pay(self, reader: int, amount: Decimal) -> None:
        self._attempt(self.library.pay_fine, self._pick(self.library.repo.readers, reader),
                      amount)

    @rule(days=st.integers(min_value=0, max_value=45))
    def time_passes(self, days: int) -> None:
        self.clock.advance(days)
        self.library.expire_uncollected_holds()

    # ------------------------------------------------------------- niezmienniki
    @invariant()
    def i1_copy_status_matches_loans(self) -> None:
        """I1: egzemplarz jest wypożyczony ⇔ ma dokładnie jedno aktywne wypożyczenie."""
        repo = self.library.repo
        for copy in repo.copies.values():
            active = [loan for loan in repo.loans.values()
                      if loan.copy_id == copy.copy_id and loan.is_active]
            assert len(active) == (1 if copy.status is CopyStatus.ON_LOAN else 0)

    @invariant()
    def i2_loan_limits_respected(self) -> None:
        """I2: nikt nie przekracza limitu wypożyczeń."""
        for reader in self.library.repo.readers.values():
            active = self.library.repo.active_loans_of(reader.reader_id)
            assert len(active) <= POLICY.max_active_loans(reader.reader_type)

    @invariant()
    def i3_balances_non_negative(self) -> None:
        """I3: zadłużenie nigdy nie jest ujemne i jest wyrażone w groszach."""
        for reader in self.library.repo.readers.values():
            assert reader.balance_due >= 0
            assert reader.balance_due == reader.balance_due.quantize(Decimal("0.01"))

    @invariant()
    def i4_no_copy_on_shelf_while_someone_waits(self) -> None:
        """I4: jeśli ktoś czeka na tytuł, żaden egzemplarz nie stoi na półce."""
        for isbn in self.isbns:
            if self.library.repo.waiting_reservations(isbn):
                assert not self.library.repo.available_copies(isbn)

    @invariant()
    def i5_held_copies_match_ready_reservations(self) -> None:
        """I5: egzemplarz odłożony ⇔ dokładnie jedna rezerwacja READY wskazuje na niego."""
        repo = self.library.repo
        for copy in repo.copies.values():
            pointing = [r for r in repo.reservations.values()
                        if r.status is ReservationStatus.READY and r.copy_id == copy.copy_id]
            assert len(pointing) == (1 if copy.status is CopyStatus.ON_HOLD else 0)

    @invariant()
    def i6_renewals_within_limit(self) -> None:
        """I6: liczba przedłużeń nie przekracza limitu."""
        assert all(loan.renewals <= POLICY.max_renewals
                   for loan in self.library.repo.loans.values())


# liczba przykładów pochodzi z profilu Hypothesis wczytanego w conftest.py
LibraryMachine.TestCase.settings = settings(stateful_step_count=40)
TestLibraryStateMachine = LibraryMachine.TestCase
