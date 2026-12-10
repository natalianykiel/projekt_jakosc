"""Test wydajnościowy (WJ-05, KA-10).

Katalog 10 000 egzemplarzy (2 000 tytułów × 5) i 1 000 czytelników;
2 000 operacji (1 000 wypożyczeń + 1 000 zwrotów) musi zająć mniej niż 1 sekundę.
"""

from __future__ import annotations

import time

import pytest

from library_lending.clock import FixedClock
from library_lending.models import ReaderType
from library_lending.service import LibraryService

from helpers import START, isbn_for

pytestmark = pytest.mark.performance

TIME_LIMIT_S = 1.0


def test_2000_operations_on_large_catalog_under_one_second() -> None:
    library = LibraryService(clock=FixedClock(START))
    copy_ids = []
    for number in range(2_000):
        isbn = library.add_book(isbn_for(number), f"Tytuł {number}", "Autor").isbn
        copy_ids.extend(library.add_copy(isbn).copy_id for _ in range(5))
    reader_ids = [library.register_reader(f"Czytelnik {n}", ReaderType.EMPLOYEE).reader_id
                  for n in range(1_000)]
    assert len(copy_ids) == 10_000

    started = time.perf_counter()
    for index, reader_id in enumerate(reader_ids):
        library.borrow(reader_id, copy_ids[index * 10])
    for index in range(len(reader_ids)):
        library.return_copy(copy_ids[index * 10])
    elapsed = time.perf_counter() - started

    print(f"\n2000 operacji: {elapsed * 1000:.1f} ms")
    assert elapsed < TIME_LIMIT_S
