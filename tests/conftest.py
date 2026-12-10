"""Wspólne fixture'y testów."""

from __future__ import annotations

import os
from typing import Callable, List

import pytest
from hypothesis import settings

from library_lending.clock import FixedClock
from library_lending.models import Book, Copy, Reader, ReaderType
from library_lending.notifications import InMemoryNotifier
from library_lending.service import LibraryService

from helpers import START, isbn_for

# Profile Hypothesis: pełny (domyślny, także w CI) i szybki — do testów mutacyjnych,
# gdzie cały zestaw testów uruchamiany jest setki razy.
settings.register_profile("pelny", max_examples=150, deadline=None)
settings.register_profile("mutacje", max_examples=25, deadline=None)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "pelny"))


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START)


@pytest.fixture
def notifier() -> InMemoryNotifier:
    return InMemoryNotifier()


@pytest.fixture
def library(clock: FixedClock, notifier: InMemoryNotifier) -> LibraryService:
    return LibraryService(clock=clock, notifier=notifier)


@pytest.fixture
def book(library: LibraryService) -> Book:
    return library.add_book(isbn_for(1), "Czysty kod", "Robert C. Martin")


@pytest.fixture
def copy(library: LibraryService, book: Book) -> Copy:
    return library.add_copy(book.isbn)


@pytest.fixture
def student(library: LibraryService) -> Reader:
    return library.register_reader("Anna Kowalska", ReaderType.STUDENT)


@pytest.fixture
def employee(library: LibraryService) -> Reader:
    return library.register_reader("dr Jan Nowak", ReaderType.EMPLOYEE)


@pytest.fixture
def make_copies(library: LibraryService) -> Callable[[int], List[Copy]]:
    """Tworzy ``n`` różnych tytułów, każdy z jednym egzemplarzem."""

    def factory(count: int) -> List[Copy]:
        copies = []
        for index in range(count):
            title = library.add_book(isbn_for(100 + index), f"Tytuł {index}", "Autor")
            copies.append(library.add_copy(title.isbn))
        return copies

    return factory
