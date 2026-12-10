"""Testy jednostkowe walidacji ISBN (RB-09).

Technika: podział na klasy równoważności + wartości brzegowe długości (9/10/11, 12/13/14).
"""

from __future__ import annotations

import pytest

from library_lending.errors import ValidationError
from library_lending.isbn import (
    is_valid_isbn,
    isbn10_check_digit,
    isbn13_check_digit,
    normalize_isbn,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "raw",
    [
        "9780306406157",  # ISBN-13 bez separatorów
        "978-0-306-40615-7",  # ISBN-13 z myślnikami
        "978 0 306 40615 7",  # ISBN-13 ze spacjami
        "0306406152",  # ISBN-10
        "080442957X",  # ISBN-10 ze znakiem kontrolnym X
        "080442957x",  # małe x też jest akceptowane
    ],
)
def test_valid_isbn_is_accepted(raw: str) -> None:
    assert is_valid_isbn(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "",  # pusty
        "9780306406158",  # zła cyfra kontrolna ISBN-13
        "0306406153",  # zła cyfra kontrolna ISBN-10
        "978030640615",  # 12 cyfr — o jedną za mało
        "97803064061570",  # 14 cyfr — o jedną za dużo
        "030640615",  # 9 cyfr
        "03064061522",  # 11 cyfr
        "97803064061X7",  # litera w środku ISBN-13
        "X306406152",  # X na niedozwolonej pozycji
        "978030640615X",  # X jako cyfra kontrolna ISBN-13
        "٩٧٨٠٣٠٦٤٠٦١٥٧",  # cyfry arabskie (str.isdigit() == True!)
        "978²306406157",  # indeks górny „²” (str.isdigit() == True!)
    ],
)
def test_invalid_isbn_is_rejected(raw: str) -> None:
    assert not is_valid_isbn(raw)


def test_normalize_removes_separators_and_uppercases_x() -> None:
    assert normalize_isbn("978-0-306-40615-7") == "9780306406157"
    assert normalize_isbn("0-8044-2957-x") == "080442957X"


@pytest.mark.parametrize("raw", ["123", None, 9780306406157])
def test_normalize_rejects_invalid_values_with_message(raw: object) -> None:
    with pytest.raises(ValidationError, match="Niepoprawny numer ISBN"):
        normalize_isbn(raw)


def test_check_digits_known_values() -> None:
    assert isbn13_check_digit("978030640615") == "7"
    # dla tego numeru zamiana wag 1↔3 daje przypadkiem tę samą cyfrę (wykryte testem mutacyjnym),
    # dlatego potrzebne są dodatkowe przykłady:
    assert isbn13_check_digit("978316148410") == "0"
    assert isbn13_check_digit("978186197876") == "9"
    assert isbn10_check_digit("030640615") == "2"
    assert isbn10_check_digit("080442957") == "X"


def test_check_digit_zero_case() -> None:
    # suma podzielna przez 10 → cyfra kontrolna 0 (a nie 10)
    assert isbn13_check_digit("000000000000") == "0"
    assert isbn10_check_digit("000000000") == "0"


@pytest.mark.parametrize("first12", ["97803064061", "9780306406150", "97803064061a"])
def test_isbn13_check_digit_requires_12_digits(first12: str) -> None:
    with pytest.raises(ValidationError):
        isbn13_check_digit(first12)


@pytest.mark.parametrize("first9", ["03064061", "0306406152", "03064061a"])
def test_isbn10_check_digit_requires_9_digits(first9: str) -> None:
    with pytest.raises(ValidationError):
        isbn10_check_digit(first9)
