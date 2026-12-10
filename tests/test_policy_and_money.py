"""Testy jednostkowe polityki wypożyczeń i obsługi kwot (RB-01, RB-02, RB-04, RB-08).

Najważniejsza technika: analiza wartości brzegowych dla naliczania kar.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from library_lending.errors import InvalidPaymentError
from library_lending.models import ReaderType
from library_lending.money import parse_money, to_money
from library_lending.policy import LendingPolicy

pytestmark = pytest.mark.unit

DUE = dt.date(2025, 3, 31)


@pytest.fixture
def policy() -> LendingPolicy:
    return LendingPolicy()


# ------------------------------------------------------------------ RB-04 kary
@pytest.mark.parametrize(
    ("days_after_due", "expected_fine"),
    [
        (-10, "0.00"),  # zwrot przed terminem
        (-1, "0.00"),
        (0, "0.00"),  # zwrot w dniu terminu — granica: jeszcze bez kary
        (1, "0.50"),  # pierwszy dzień spóźnienia
        (2, "1.00"),
        (19, "9.50"),
        (20, "10.00"),  # kara równa progowi blokady
        (59, "29.50"),  # ostatni dzień poniżej limitu
        (60, "30.00"),  # dokładnie limit kary
        (61, "30.00"),  # powyżej limitu — kara nie rośnie
        (365, "30.00"),
    ],
)
def test_fine_boundary_values(policy: LendingPolicy, days_after_due: int,
                              expected_fine: str) -> None:
    returned = DUE + dt.timedelta(days=days_after_due)
    assert policy.calculate_fine(DUE, returned) == Decimal(expected_fine)


def test_fine_counts_calendar_days_across_leap_day(policy: LendingPolicy) -> None:
    # 2024 — rok przestępny: 28.02 → 01.03 to 2 dni
    assert policy.calculate_fine(dt.date(2024, 2, 28), dt.date(2024, 3, 1)) == Decimal("1.00")
    # 2025 — rok zwykły: 28.02 → 01.03 to 1 dzień
    assert policy.calculate_fine(dt.date(2025, 2, 28), dt.date(2025, 3, 1)) == Decimal("0.50")


def test_fine_has_two_decimal_places(policy: LendingPolicy) -> None:
    fine = policy.calculate_fine(DUE, DUE + dt.timedelta(days=3))
    assert fine == Decimal("1.50")
    assert str(fine) == "1.50"


def test_custom_daily_fine_is_rounded_to_grosz() -> None:
    policy = LendingPolicy(daily_fine=Decimal("0.333"))
    assert policy.calculate_fine(DUE, DUE + dt.timedelta(days=1)) == Decimal("0.33")
    assert policy.calculate_fine(DUE, DUE + dt.timedelta(days=3)) == Decimal("1.00")


# -------------------------------------------------- RB-01, RB-02 limity i terminy
@pytest.mark.parametrize(
    ("reader_type", "days", "limit"),
    [(ReaderType.STUDENT, 30, 5), (ReaderType.EMPLOYEE, 60, 10)],
)
def test_loan_period_and_limit_per_reader_type(policy: LendingPolicy, reader_type: ReaderType,
                                               days: int, limit: int) -> None:
    assert policy.loan_period(reader_type) == days
    assert policy.max_active_loans(reader_type) == limit
    assert policy.due_date(reader_type, DUE) == DUE + dt.timedelta(days=days)


def test_due_date_crosses_year_boundary(policy: LendingPolicy) -> None:
    assert policy.due_date(ReaderType.STUDENT, dt.date(2025, 12, 15)) == dt.date(2026, 1, 14)


@pytest.mark.parametrize(
    ("balance", "blocked"),
    [("0.00", False), ("9.99", False), ("10.00", True), ("10.01", True)],
)
def test_block_threshold_boundary(policy: LendingPolicy, balance: str, blocked: bool) -> None:
    assert policy.blocks_account(Decimal(balance)) is blocked


@pytest.mark.parametrize(
    "kwargs",
    [
        {"loan_days": {ReaderType.STUDENT: 30}},  # brak okresu dla pracownika
        {"max_loans": {ReaderType.STUDENT: 5}},  # brak limitu dla pracownika
        {"loan_days": {ReaderType.STUDENT: 0, ReaderType.EMPLOYEE: 60}},
        {"max_loans": {ReaderType.STUDENT: 5, ReaderType.EMPLOYEE: 0}},
        {"renewal_days": 0},
        {"pickup_days": -1},
        {"max_active_reservations": 0},
        {"max_renewals": -1},
        {"daily_fine": Decimal("-0.50")},
        {"max_fine_per_loan": Decimal("-1")},
        {"block_threshold": Decimal("0")},
    ],
)
def test_policy_rejects_invalid_configuration(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        LendingPolicy(**kwargs)


def test_policy_allows_zero_renewals() -> None:
    assert LendingPolicy(max_renewals=0).max_renewals == 0


def test_smallest_valid_policy_is_accepted() -> None:
    """Wartości brzegowe po stronie poprawnej: 1 dzień, limit 1, kara 0 zł, próg 0,01 zł."""
    policy = LendingPolicy(
        loan_days={ReaderType.STUDENT: 1, ReaderType.EMPLOYEE: 1},
        max_loans={ReaderType.STUDENT: 1, ReaderType.EMPLOYEE: 1},
        max_renewals=0, renewal_days=1, max_active_reservations=1, pickup_days=1,
        daily_fine=Decimal("0"), max_fine_per_loan=Decimal("0"), block_threshold=Decimal("0.01"),
    )
    assert policy.calculate_fine(DUE, DUE + dt.timedelta(days=100)) == Decimal("0.00")
    assert policy.due_date(ReaderType.STUDENT, DUE) == DUE + dt.timedelta(days=1)


def test_policy_cannot_be_modified_at_runtime(policy: LendingPolicy) -> None:
    with pytest.raises(FrozenInstanceError):
        policy.daily_fine = Decimal("100")


# ------------------------------------------------------------- RB-08 kwoty
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12.50", "12.50"),
        ("12,50", "12.50"),  # polski przecinek
        (" 3 ", "3.00"),
        ("0.01", "0.01"),
        (Decimal("7.5"), "7.50"),
        ("1.500", "1.50"),  # zera końcowe są dozwolone
    ],
)
def test_parse_money_accepts_valid_amounts(raw: object, expected: str) -> None:
    assert parse_money(raw) == Decimal(expected)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (1.10, "float"),
        (5, "float"),
        ("abc", "Niepoprawna kwota"),
        ("", "Niepoprawna kwota"),
        ("NaN", "skończoną"),
        ("Infinity", "skończoną"),
        ("1.005", "dwa miejsca"),
        ("0.001", "dwa miejsca"),
        ("1E+40", "zakresem"),
    ],
)
def test_parse_money_rejects_invalid_amounts(raw: object, message: str) -> None:
    with pytest.raises(InvalidPaymentError, match=message):
        parse_money(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0.005", "0.01"), ("0.004", "0.00"), ("2.675", "2.68"), ("-0.005", "-0.01")],
)
def test_to_money_rounds_half_up(raw: str, expected: str) -> None:
    assert to_money(Decimal(raw)) == Decimal(expected)
