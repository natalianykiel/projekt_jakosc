"""Walidacja i normalizacja numerów ISBN-10 oraz ISBN-13 (reguła RB-09)."""

from __future__ import annotations

from library_lending.errors import ValidationError

_ASCII_DIGITS = frozenset("0123456789")
_SEPARATORS = frozenset("- ")


def _is_ascii_digits(text: str) -> bool:
    """Sprawdza, czy tekst składa się wyłącznie z cyfr 0-9.

    Celowo nie używamy ``str.isdigit()``, które akceptuje też np. „²” lub cyfry arabskie.
    """
    return text != "" and all(char in _ASCII_DIGITS for char in text)


def _strip(raw: str) -> str:
    """Usuwa separatory (myślniki, spacje) i zamienia „x” na „X”."""
    return "".join(char for char in raw if char not in _SEPARATORS).upper()


def isbn13_check_digit(first12: str) -> str:
    """Zwraca cyfrę kontrolną ISBN-13 dla podanych 12 pierwszych cyfr."""
    if len(first12) != 12 or not _is_ascii_digits(first12):
        raise ValidationError("Do wyliczenia cyfry kontrolnej ISBN-13 potrzeba dokładnie 12 cyfr.")
    total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(first12))
    return str((10 - total % 10) % 10)


def isbn10_check_digit(first9: str) -> str:
    """Zwraca znak kontrolny ISBN-10 (cyfra lub „X”) dla 9 pierwszych cyfr."""
    if len(first9) != 9 or not _is_ascii_digits(first9):
        raise ValidationError("Do wyliczenia znaku kontrolnego ISBN-10 potrzeba dokładnie 9 cyfr.")
    total = sum(int(digit) * (10 - index) for index, digit in enumerate(first9))
    check = (11 - total % 11) % 11
    return "X" if check == 10 else str(check)


def is_valid_isbn(raw: str) -> bool:
    """Zwraca ``True``, jeśli tekst jest poprawnym numerem ISBN-10 albo ISBN-13."""
    code = _strip(raw)
    if len(code) == 13 and _is_ascii_digits(code):
        return isbn13_check_digit(code[:12]) == code[12]
    if len(code) == 10 and _is_ascii_digits(code[:9]):
        return isbn10_check_digit(code[:9]) == code[9]
    return False


def normalize_isbn(raw: object) -> str:
    """Zwraca ISBN bez separatorów albo zgłasza ``ValidationError``."""
    if not isinstance(raw, str) or not is_valid_isbn(raw):
        raise ValidationError(f"Niepoprawny numer ISBN: {raw!r}.")
    return _strip(raw)
