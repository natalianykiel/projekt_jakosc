"""Demonstracja działania systemu: ``python -m library_lending``."""

from __future__ import annotations

import datetime as dt

from library_lending.clock import FixedClock
from library_lending.errors import LibraryError
from library_lending.models import ReaderType
from library_lending.notifications import InMemoryNotifier
from library_lending.service import LibraryService


def main() -> int:
    """Odtwarza krótki scenariusz: wypożyczenie, rezerwacja, zwrot po terminie i wpłata."""
    clock = FixedClock(dt.date(2025, 10, 1))
    notifier = InMemoryNotifier()
    library = LibraryService(clock=clock, notifier=notifier)

    book = library.add_book("978-0-306-40615-7", "Inżynieria oprogramowania", "I. Sommerville")
    copy = library.add_copy(book.isbn)
    anna = library.register_reader("Anna Kowalska", ReaderType.STUDENT)
    piotr = library.register_reader("Piotr Nowak", ReaderType.EMPLOYEE)

    loan = library.borrow(anna.reader_id, copy.copy_id)
    print(f"[{clock.today()}] {anna.name} wypożycza {copy.copy_id}, termin zwrotu {loan.due_date}")

    reservation = library.reserve(piotr.reader_id, book.isbn)
    print(f"[{clock.today()}] {piotr.name} rezerwuje tytuł ({reservation.reservation_id})")

    try:
        library.renew(loan.loan_id)
    except LibraryError as error:
        print(f"[{clock.today()}] Przedłużenie odrzucone: {error}")

    clock.advance(35)
    library.return_copy(copy.copy_id)
    print(f"[{clock.today()}] Zwrot po terminie — kara {loan.fine} zł")
    for message in notifier.messages_for(piotr.reader_id):
        print(f"[{clock.today()}] Powiadomienie dla {piotr.name}: {message}")

    remaining = library.pay_fine(anna.reader_id, "2.50")
    print(f"[{clock.today()}] {anna.name} wpłaca 2.50 zł, pozostało {remaining} zł")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
