"""Powiadomienia czytelników (np. e-mail o odłożonym egzemplarzu)."""

from __future__ import annotations

from typing import List, Protocol, Tuple


class Notifier(Protocol):
    """Interfejs kanału powiadomień."""

    def notify(self, reader_id: str, message: str) -> None:
        """Wysyła wiadomość do czytelnika."""


class InMemoryNotifier:
    """Prosta implementacja zapamiętująca wysłane wiadomości (demo i testy)."""

    def __init__(self) -> None:
        self.sent: List[Tuple[str, str]] = []

    def notify(self, reader_id: str, message: str) -> None:
        """Zapisuje wiadomość zamiast ją wysyłać."""
        self.sent.append((reader_id, message))

    def messages_for(self, reader_id: str) -> List[str]:
        """Zwraca wiadomości wysłane do danego czytelnika."""
        return [message for recipient, message in self.sent if recipient == reader_id]
