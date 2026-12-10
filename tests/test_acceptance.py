"""Scenariusze akceptacyjne S1–S4 (historyjki użytkownika, format Given / When / Then).

Każdy scenariusz przechodzi przez kilka operacji tak, jak zrobiłby to bibliotekarz.
"""

from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from library_lending import __main__ as demo
from library_lending.clock import FixedClock
from library_lending.errors import ReaderBlockedError, RenewalNotAllowedError
from library_lending.models import Book, Copy, CopyStatus, Reader, ReaderType, ReservationStatus
from library_lending.notifications import InMemoryNotifier
from library_lending.service import LibraryService

from helpers import isbn_for

pytestmark = pytest.mark.acceptance


def test_s1_student_borrows_renews_and_returns_on_time(library: LibraryService,
                                                       clock: FixedClock, student: Reader,
                                                       copy: Copy) -> None:
    # Given: studentka i dostępny egzemplarz
    # When: wypożycza, po 25 dniach przedłuża i oddaje w 50. dniu
    loan = library.borrow(student.reader_id, copy.copy_id)
    clock.advance(25)
    library.renew(loan.loan_id)
    clock.advance(25)
    library.return_copy(copy.copy_id)
    # Then: brak kary, egzemplarz wraca na półkę, konto aktywne
    assert loan.fine == Decimal("0.00")
    assert copy.status is CopyStatus.AVAILABLE
    assert not library.is_blocked(student.reader_id)


def test_s2_late_return_fine_and_payment(library: LibraryService, clock: FixedClock,
                                         student: Reader, copy: Copy) -> None:
    # Given: wypożyczenie studenta (termin 30 dni)
    library.borrow(student.reader_id, copy.copy_id)
    # When: zwrot 10 dni po terminie
    clock.advance(40)
    loan = library.return_copy(copy.copy_id)
    # Then: kara 10 × 0,50 zł = 5,00 zł, konto jeszcze nie jest zablokowane (próg 10 zł)
    assert loan.fine == Decimal("5.00")
    assert not library.is_blocked(student.reader_id)
    # And: po wpłacie całości zadłużenie wynosi 0
    assert library.pay_fine(student.reader_id, "5.00") == Decimal("0.00")


def test_s3_reservation_queue_with_uncollected_hold(library: LibraryService, clock: FixedClock,
                                                    notifier: InMemoryNotifier, student: Reader,
                                                    book: Book, copy: Copy) -> None:
    # Given: A wypożycza jedyny egzemplarz, B i C ustawiają się w kolejce
    reader_b = library.register_reader("B", ReaderType.STUDENT)
    reader_c = library.register_reader("C", ReaderType.EMPLOYEE)
    loan = library.borrow(student.reader_id, copy.copy_id)
    res_b = library.reserve(reader_b.reader_id, book.isbn)
    res_c = library.reserve(reader_c.reader_id, book.isbn)
    # When: A próbuje przedłużyć — odmowa, bo ktoś czeka
    with pytest.raises(RenewalNotAllowedError):
        library.renew(loan.loan_id)
    # When: A oddaje, B dostaje powiadomienie, ale nie odbiera w ciągu 3 dni
    clock.advance(20)
    library.return_copy(copy.copy_id)
    assert res_b.status is ReservationStatus.READY
    assert notifier.messages_for(reader_b.reader_id)
    clock.advance(4)
    library.expire_uncollected_holds()
    # Then: rezerwacja B wygasa, egzemplarz trafia do C, który go wypożycza
    assert res_b.status is ReservationStatus.EXPIRED
    assert res_c.status is ReservationStatus.READY
    library.borrow(reader_c.reader_id, copy.copy_id)
    assert res_c.status is ReservationStatus.FULFILLED
    assert copy.status is CopyStatus.ON_LOAN


def test_s4_long_overdue_blocks_account_until_paid(library: LibraryService, clock: FixedClock,
                                                   student: Reader, copy: Copy) -> None:
    other = library.add_copy(library.add_book(isbn_for(50), "Refaktoryzacja", "M. Fowler").isbn)
    # Given: studentka przetrzymuje książkę pół roku
    library.borrow(student.reader_id, copy.copy_id)
    clock.advance(180)
    # Then: w trakcie przetrzymania konto jest zablokowane
    with pytest.raises(ReaderBlockedError, match="przetrzymane"):
        library.borrow(student.reader_id, other.copy_id)
    # When: oddaje książkę — kara jest ograniczona do 30 zł
    loan = library.return_copy(copy.copy_id)
    assert loan.fine == Decimal("30.00")
    # Then: konto nadal zablokowane z powodu kar
    with pytest.raises(ReaderBlockedError, match="nieopłacone kary"):
        library.borrow(student.reader_id, other.copy_id)
    # When: wpłaca 20,01 zł (zostaje 9,99 zł < progu 10 zł)
    library.pay_fine(student.reader_id, "20.01")
    # Then: może znowu wypożyczać
    assert library.borrow(student.reader_id, other.copy_id).is_active


DEMO_OUTPUT = """\
[2025-10-01] Anna Kowalska wypożycza EGZ-1, termin zwrotu 2025-10-31
[2025-10-01] Piotr Nowak rezerwuje tytuł (REZ-1)
[2025-10-01] Przedłużenie odrzucone: Na ten tytuł czekają inni czytelnicy.
[2025-11-05] Zwrot po terminie — kara 2.50 zł
[2025-11-05] Powiadomienie dla Piotr Nowak: Egzemplarz EGZ-1 („Inżynieria oprogramowania”) \
czeka na odbiór do 2025-11-08.
[2025-11-05] Anna Kowalska wpłaca 2.50 zł, pozostało 0.00 zł
"""


def test_demo_output(capsys: pytest.CaptureFixture[str]) -> None:
    """Test charakteryzacyjny (golden master) scenariusza demonstracyjnego."""
    assert demo.main() == 0
    assert capsys.readouterr().out == DEMO_OUTPUT


def test_demo_runs_as_module() -> None:
    source_dir = Path(demo.__file__).resolve().parents[1]
    environment = {**os.environ, "PYTHONPATH": str(source_dir), "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, "-m", "library_lending"], capture_output=True,
                            text=True, encoding="utf-8", env=environment, check=False)
    assert result.returncode == 0
    assert result.stdout == DEMO_OUTPUT
