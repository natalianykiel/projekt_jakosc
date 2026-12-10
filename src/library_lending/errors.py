"""Wyjątki domenowe systemu wypożyczeń.

Każda odrzucona operacja zgłasza wyjątek dziedziczący po ``LibraryError``
z komunikatem po polsku, zrozumiałym dla bibliotekarza (wymaganie WJ-06).
"""


class LibraryError(Exception):
    """Bazowy wyjątek dla wszystkich odrzuconych operacji biblioteki."""


class ValidationError(LibraryError):
    """Niepoprawne dane wejściowe (np. błędny ISBN, puste pole)."""


class NotFoundError(LibraryError):
    """Nie znaleziono obiektu o podanym identyfikatorze."""


class ReaderBlockedError(LibraryError):
    """Konto czytelnika jest zablokowane (nieopłacone kary lub przetrzymane książki)."""


class LoanLimitExceededError(LibraryError):
    """Przekroczono limit jednoczesnych wypożyczeń czytelnika."""


class CopyNotAvailableError(LibraryError):
    """Egzemplarz nie może zostać wypożyczony przez tego czytelnika."""


class RenewalNotAllowedError(LibraryError):
    """Przedłużenie wypożyczenia jest niedozwolone."""


class ReservationNotAllowedError(LibraryError):
    """Rezerwacja tytułu jest niedozwolona."""


class InvalidOperationError(LibraryError):
    """Operacja niedozwolona w bieżącym stanie obiektu (np. ponowny zwrot)."""


class InvalidPaymentError(LibraryError):
    """Niepoprawna kwota wpłaty."""
