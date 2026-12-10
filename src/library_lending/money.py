"""Operacje na kwotach pieniężnych.

Wszystkie kwoty są przechowywane jako ``Decimal`` z dokładnością do 1 grosza.
Typ ``float`` jest odrzucany, bo nie reprezentuje dokładnie kwot takich jak 0,10 zł
(ryzyko RZ-01 — błędne naliczanie kar).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Union

from library_lending.errors import InvalidPaymentError

GROSZ = Decimal("0.01")
ZERO = Decimal("0.00")


def to_money(value: Decimal) -> Decimal:
    """Zaokrągla kwotę do pełnych groszy (połówki w górę)."""
    return value.quantize(GROSZ, rounding=ROUND_HALF_UP)


def parse_money(amount: Union[Decimal, str]) -> Decimal:
    """Zamienia kwotę podaną jako ``Decimal`` lub tekst (np. ``"12,50"``) na ``Decimal``.

    Zgłasza ``InvalidPaymentError`` dla typu ``float``, tekstu niebędącego liczbą,
    wartości nieskończonych oraz kwot z więcej niż dwoma miejscami po przecinku.
    """
    if isinstance(amount, Decimal):
        value = amount
    elif isinstance(amount, str):
        try:
            value = Decimal(amount.strip().replace(",", "."))
        except InvalidOperation:
            raise InvalidPaymentError(f"Niepoprawna kwota: {amount!r}.") from None
    else:
        raise InvalidPaymentError(
            "Kwotę należy podać jako Decimal lub tekst (np. '12.50') — typ float jest niedokładny."
        )
    if not value.is_finite():
        raise InvalidPaymentError("Kwota musi być skończoną liczbą.")
    try:
        rounded = value.quantize(GROSZ)
    except InvalidOperation:
        raise InvalidPaymentError("Kwota jest poza obsługiwanym zakresem.") from None
    if rounded != value:
        raise InvalidPaymentError("Kwota może mieć najwyżej dwa miejsca po przecinku.")
    return rounded
