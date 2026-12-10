"""Funkcje pomocnicze używane w wielu plikach testowych."""

from __future__ import annotations

import copy as copy_module
import datetime as dt
from typing import Any, Dict

from library_lending.isbn import isbn13_check_digit
from library_lending.service import LibraryService

START = dt.date(2025, 3, 3)


def isbn_for(number: int) -> str:
    """Generuje poprawny ISBN-13 dla danego numeru (dane testowe)."""
    first12 = f"97883{number:07d}"
    return first12 + isbn13_check_digit(first12)


def snapshot(service: LibraryService) -> Dict[str, Any]:
    """Głęboka kopia całego stanu repozytorium — do sprawdzania atomowości operacji."""
    return copy_module.deepcopy(vars(service.repo))
