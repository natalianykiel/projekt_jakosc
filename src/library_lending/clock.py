"""Źródło bieżącej daty.

Serwis nie wywołuje ``date.today()`` bezpośrednio, tylko korzysta z wstrzykniętego
zegara. Dzięki temu testy mogą „przesuwać czas” (ryzyko RZ-04 — błędy na granicach dat).
"""

from __future__ import annotations

import datetime as dt
from typing import Protocol


class Clock(Protocol):
    """Interfejs zegara."""

    def today(self) -> dt.date:
        """Zwraca bieżącą datę."""


class SystemClock:
    """Zegar produkcyjny — data systemowa."""

    def today(self) -> dt.date:
        """Zwraca dzisiejszą datę systemową."""
        return dt.date.today()


class FixedClock:
    """Zegar testowy z ręcznie ustawianą datą."""

    def __init__(self, start: dt.date) -> None:
        self._current = start

    def today(self) -> dt.date:
        """Zwraca ustawioną datę."""
        return self._current

    def advance(self, days: int) -> None:
        """Przesuwa zegar o podaną liczbę dni (tylko do przodu)."""
        if days < 0:
            raise ValueError("Zegar nie może cofać się w czasie.")
        self._current += dt.timedelta(days=days)
