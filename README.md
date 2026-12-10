# System wypożyczeń biblioteki

Projekt z przedmiotu **Jakość oprogramowania** (Uniwersytet Łódzki).
Autorka: **Natalia Nykiel**

Prototyp systemu wypożyczeń w bibliotece uczelnianej napisany w Pythonie (3.9 lub nowszy) wraz z zestawem
testów automatycznych i raportami z narzędzi jakości. Kod aplikacji nie używa żadnych zewnętrznych bibliotek;
dodatkowe pakiety są potrzebne tylko do testów i analizy.

## Funkcjonalności

* katalog książek (ISBN, tytuł, autor) i egzemplarzy,
* rejestracja czytelników: student (5 książek na 30 dni) i pracownik (10 książek na 60 dni),
* wypożyczenia i zwroty,
* kary za przetrzymanie: 0,50 zł za dzień, najwyżej 30 zł za jedno wypożyczenie,
* blokada konta przy karach od 10 zł albo przy przetrzymanej książce,
* przedłużenia o 30 dni (najwyżej 2 razy),
* rezerwacje z kolejką; zwrócony egzemplarz czeka 3 dni na pierwszą osobę z kolejki,
* powiadomienia o egzemplarzu czekającym na odbiór,
* wpłaty na poczet kar,
* raport przeterminowanych wypożyczeń.

Każda odrzucona operacja zgłasza wyjątek z komunikatem po polsku i **nie zmienia stanu systemu**
(najpierw sprawdzane są wszystkie warunki, dopiero potem wprowadzane zmiany).

## Uruchomienie

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m library_lending
pytest
```

Polecenie `python -m library_lending` uruchamia krótką demonstrację:

```text
[2025-10-01] Anna Kowalska wypożycza EGZ-1, termin zwrotu 2025-10-31
[2025-10-01] Piotr Nowak rezerwuje tytuł (REZ-1)
[2025-10-01] Przedłużenie odrzucone: Na ten tytuł czekają inni czytelnicy.
[2025-11-05] Zwrot po terminie — kara 2.50 zł
[2025-11-05] Powiadomienie dla Piotr Nowak: Egzemplarz EGZ-1 („Inżynieria oprogramowania”) czeka na odbiór do 2025-11-08.
[2025-11-05] Anna Kowalska wpłaca 2.50 zł, pozostało 0.00 zł
```

Przykład użycia w Pythonie:

```python
import datetime as dt
from library_lending import FixedClock, LibraryService, ReaderType

clock = FixedClock(dt.date(2025, 3, 3))
library = LibraryService(clock=clock)
book = library.add_book("978-0-306-40615-7", "Inżynieria oprogramowania", "I. Sommerville")
copy = library.add_copy(book.isbn)
anna = library.register_reader("Anna Kowalska", ReaderType.STUDENT)

loan = library.borrow(anna.reader_id, copy.copy_id)
print(loan.loan_id, loan.due_date)                # WYP-1 2025-04-02
clock.advance(35)
library.return_copy(copy.copy_id)
print(loan.fine)                                  # 2.50
print(library.pay_fine(anna.reader_id, "2.50"))   # 0.00
```

## Struktura projektu

```text
src/library_lending/
├── __init__.py        publiczne API pakietu
├── __main__.py        demonstracja (python -m library_lending)
├── service.py         LibraryService — wszystkie operacje biblioteki
├── policy.py          LendingPolicy — parametry regulaminu
├── models.py          klasy danych i stany obiektów
├── repository.py      InMemoryRepository — dane w pamięci
├── money.py           kwoty pieniężne (Decimal)
├── isbn.py            walidacja numerów ISBN
├── clock.py           zegar systemowy i testowy
├── notifications.py   powiadomienia czytelników
└── errors.py          wyjątki z komunikatami po polsku
tests/                 testy (198)
raporty/               wyniki narzędzi jakości
scripts/               generuj_raporty.sh, mutmut_runner.sh
.github/workflows/     ci.yml — automatyczne testy w GitHub Actions
```

## Moduły i funkcje

### `service.py` — klasa `LibraryService`

Główna klasa systemu: wszystkie operacje wykonywane przez bibliotekarza. Konstruktor przyjmuje opcjonalnie
`repository`, `policy`, `clock` i `notifier`; bez argumentów używa wartości domyślnych.

| Metoda | Co robi |
|---|---|
| `add_book(isbn, title, author)` | Dodaje tytuł do katalogu; sprawdza ISBN i pola tekstowe. |
| `add_copy(isbn)` | Dodaje egzemplarz; jeśli ktoś czeka na tytuł, egzemplarz od razu jest dla niego odkładany. |
| `register_reader(name, reader_type)` | Rejestruje czytelnika (student albo pracownik). |
| `borrow(reader_id, copy_id)` | Wypożycza egzemplarz: sprawdza blokadę, limit, czy czytelnik nie ma już tego tytułu i czy egzemplarz nie czeka na kogoś innego. |
| `return_copy(copy_id)` | Przyjmuje zwrot, nalicza karę i odkłada egzemplarz dla pierwszej osoby z kolejki albo odstawia go na półkę. |
| `renew(loan_id)` | Przedłuża wypożyczenie o 30 dni od bieżącego terminu. |
| `reserve(reader_id, isbn)` | Dopisuje czytelnika do kolejki oczekujących na tytuł. |
| `cancel_reservation(reservation_id)` | Anuluje rezerwację; odłożony egzemplarz przechodzi do następnej osoby. |
| `queue_position(reservation_id)` | Zwraca pozycję w kolejce (1 = pierwsza). |
| `expire_uncollected_holds()` | Zadanie dzienne: wygasza nieodebrane rezerwacje i przekazuje egzemplarze dalej. |
| `pay_fine(reader_id, amount)` | Przyjmuje wpłatę; zwraca pozostałe zadłużenie. |
| `block_reasons(reader_id)` | Lista powodów blokady konta (pusta = konto aktywne). |
| `is_blocked(reader_id)` | Czy konto jest zablokowane. |
| `overdue_loans()` | Raport przeterminowanych wypożyczeń od najstarszego terminu. |

Metody pomocnicze (prywatne): `_require_text` (sprawdza pola tekstowe, najwyżej 200 znaków),
`_ensure_not_blocked`, `_ensure_loan_limit`, `_borrowed_isbns`, `_reservation_released_by_borrow`, `_own_hold`,
`_ensure_can_reserve`, `_shelve_or_hold` (odkłada egzemplarz albo odstawia go na półkę) i `_notify`
(awaria powiadomień jest zapisywana w logu i nie przerywa zwrotu).

### `policy.py` — klasa `LendingPolicy`

Wszystkie parametry regulaminu w jednym miejscu (klasa niezmienna, `frozen=True`):

| Pole | Domyślnie |
|---|---|
| `loan_days` | student 30, pracownik 60 dni |
| `max_loans` | student 5, pracownik 10 |
| `max_renewals` / `renewal_days` | 2 przedłużenia po 30 dni |
| `daily_fine` / `max_fine_per_loan` | 0,50 zł za dzień / najwyżej 30,00 zł |
| `block_threshold` | 10,00 zł |
| `max_active_reservations` | 3 |
| `pickup_days` | 3 dni na odbiór |

Metody: `loan_period`, `due_date`, `max_active_loans`, `days_overdue`, `calculate_fine`, `blocks_account`.
Metoda `__post_init__` odrzuca błędną konfigurację (np. ujemne kary, zerowy limit).

### `models.py`

* `ReaderType`: `STUDENT`, `EMPLOYEE`.
* `CopyStatus`: `AVAILABLE` (dostępny), `ON_LOAN` (wypożyczony), `ON_HOLD` (odłożony dla rezerwującego).
* `ReservationStatus`: `WAITING`, `READY`, `FULFILLED`, `CANCELLED`, `EXPIRED`.
* Klasy danych: `Book`, `Copy`, `Reader` (z polem `balance_due` — zadłużenie),
  `Loan` (`is_active`, `is_overdue()`), `Reservation` (`is_active`, `is_pickup_expired()`).

### Pozostałe moduły

| Moduł | Najważniejsze elementy |
|---|---|
| `money.py` | `parse_money` — zamienia tekst (`"12,50"`) lub `Decimal` na kwotę; odrzuca `float`, NaN, nieskończoność i więcej niż 2 miejsca po przecinku. `to_money` — zaokrągla do grosza (połówki w górę). Stałe `GROSZ`, `ZERO`. |
| `isbn.py` | `is_valid_isbn`, `normalize_isbn` (usuwa myślniki i spacje), `isbn13_check_digit`, `isbn10_check_digit`. Cyfry są sprawdzane jako 0–9, bo `str.isdigit()` przepuszcza np. „²”. |
| `repository.py` | `InMemoryRepository`: `next_id` (identyfikatory `EGZ-1`, `CZ-1`, `WYP-1`, `REZ-1`), metody `add_*` i `get_*`, `close_loan`, `copies_of`, `available_copies`, `active_loan_for_copy`, `active_loans_of`, `active_loans`, `active_reservations_of`, `waiting_reservations`, `first_waiting_reservation`, `ready_reservation_for_copy`, `held_copy`. |
| `clock.py` | `Clock` (interfejs), `SystemClock` (data systemowa), `FixedClock` z metodą `advance(days)` — w testach pozwala „przesuwać czas”. |
| `notifications.py` | `Notifier` (interfejs), `InMemoryNotifier` z metodami `notify` i `messages_for`. |
| `errors.py` | Wyjątki opisane niżej. |
| `__main__.py` | `main()` — demonstracja działania. |

Wyjątki (wszystkie dziedziczą po `LibraryError`):

| Wyjątek | Kiedy |
|---|---|
| `ValidationError` | błędny ISBN, puste lub za długie pole tekstowe |
| `NotFoundError` | nieznany identyfikator |
| `ReaderBlockedError` | konto zablokowane (kary lub przetrzymanie) |
| `LoanLimitExceededError` | przekroczony limit wypożyczeń |
| `CopyNotAvailableError` | egzemplarz wypożyczony, odłożony dla innej osoby albo czytelnik ma już ten tytuł |
| `RenewalNotAllowedError` | przedłużenie niedozwolone |
| `ReservationNotAllowedError` | rezerwacja niedozwolona |
| `InvalidOperationError` | operacja niemożliwa w danym stanie (np. zwrot niewypożyczonego egzemplarza) |
| `InvalidPaymentError` | niepoprawna kwota wpłaty |

## Testy

198 testów, wszystkie zaliczone:

| Rodzaj | Liczba | Pliki | Uruchomienie |
|---|---|---|---|
| jednostkowe | 96 | `test_isbn.py`, `test_models.py`, `test_policy_and_money.py` | `pytest -m unit` |
| integracyjne | 87 | `test_borrowing.py`, `test_catalog.py`, `test_renewals.py`, `test_reservations.py`, `test_returns_and_payments.py` | `pytest -m integration` |
| akceptacyjne | 6 | `test_acceptance.py` | `pytest -m acceptance` |
| oparte na własnościach | 8 | `test_properties.py` | `pytest -m property` |
| wydajnościowe | 1 | `test_performance.py` | `pytest -m performance` |

Zastosowane techniki: klasy równoważności, wartości brzegowe, tablice decyzyjne, przejścia stanów,
testy oparte na własnościach (Hypothesis), scenariusze akceptacyjne (Given / When / Then).

Wspólne elementy testów:
* `conftest.py` — fixtury `clock` (`FixedClock`), `notifier`, `library`, `book`, `copy`, `student`, `employee`, `make_copies`,
* `helpers.py` — `isbn_for` (generuje poprawny ISBN), `snapshot` (zapis stanu systemu do sprawdzenia, czy odrzucona operacja niczego nie zmieniła).

### Testy jednostkowe

`test_isbn.py`

| Test | Co sprawdza |
|---|---|
| `test_valid_isbn_is_accepted` | poprawne ISBN-13 i ISBN-10 (z myślnikami, spacjami, znakiem X) |
| `test_invalid_isbn_is_rejected` | zła cyfra kontrolna, zła długość, litery, cyfry arabskie i „²” |
| `test_normalize_removes_separators_and_uppercases_x` | usuwanie separatorów, „x” → „X” |
| `test_normalize_rejects_invalid_values_with_message` | błędne wartości dają `ValidationError` z komunikatem |
| `test_check_digits_known_values` | cyfry kontrolne dla znanych numerów |
| `test_check_digit_zero_case` | przypadek, gdy cyfra kontrolna wynosi 0 |
| `test_isbn13_check_digit_requires_12_digits` | wyliczenie cyfry ISBN-13 wymaga dokładnie 12 cyfr |
| `test_isbn10_check_digit_requires_9_digits` | wyliczenie znaku ISBN-10 wymaga dokładnie 9 cyfr |

`test_policy_and_money.py`

| Test | Co sprawdza |
|---|---|
| `test_fine_boundary_values` | 11 wartości brzegowych kary: od zwrotu przed terminem po 365 dni spóźnienia |
| `test_fine_counts_calendar_days_across_leap_day` | 28.02 → 01.03.2024 to 2 dni spóźnienia |
| `test_fine_has_two_decimal_places` | kara ma zawsze 2 miejsca po przecinku |
| `test_custom_daily_fine_is_rounded_to_grosz` | zaokrąglenie kary do grosza przy nietypowej stawce |
| `test_loan_period_and_limit_per_reader_type` | okres i limit dla studenta i pracownika |
| `test_due_date_crosses_year_boundary` | termin zwrotu przechodzący na nowy rok |
| `test_block_threshold_boundary` | granica progu blokady 10 zł |
| `test_policy_rejects_invalid_configuration` | 11 błędnych konfiguracji regulaminu |
| `test_policy_allows_zero_renewals` | regulamin bez przedłużeń jest dozwolony |
| `test_smallest_valid_policy_is_accepted` | najmniejsze poprawne wartości (1 dzień, limit 1, kara 0 zł) |
| `test_policy_cannot_be_modified_at_runtime` | regulaminu nie da się zmienić po utworzeniu |
| `test_parse_money_accepts_valid_amounts` | `"12.50"`, `"12,50"`, `" 3 "`, `Decimal` |
| `test_parse_money_rejects_invalid_amounts` | `float`, tekst, NaN, nieskończoność, 3 miejsca po przecinku, za duża liczba |
| `test_to_money_rounds_half_up` | zaokrąglanie połówek w górę |

`test_models.py`

| Test | Co sprawdza |
|---|---|
| `test_new_objects_have_safe_defaults` | wartości domyślne nowych obiektów (dostępny egzemplarz, zadłużenie 0 zł itd.) |
| `test_polish_labels_shown_to_users` | polskie nazwy stanów widoczne dla użytkownika |
| `test_pickup_is_not_expired_without_deadline` | rezerwacja bez terminu odbioru nie wygasa |

### Testy integracyjne

`test_borrowing.py`

| Test | Co sprawdza |
|---|---|
| `test_borrow_creates_loan_and_marks_copy` | wypożyczenie z terminem 30 dni, egzemplarz „wypożyczony” |
| `test_employee_gets_60_days` | termin 60 dni dla pracownika |
| `test_loan_limit_boundary` | 5. (10.) wypożyczenie przechodzi, 6. (11.) jest odrzucane |
| `test_returning_one_book_frees_a_slot` | po zwrocie można znowu wypożyczyć |
| `test_copy_already_on_loan_cannot_be_borrowed` | nie można wypożyczyć wypożyczonego egzemplarza |
| `test_second_copy_of_same_title_is_refused` | drugi egzemplarz tego samego tytułu jest odrzucany |
| `test_block_threshold_on_borrow` | zadłużenie 9,99 / 10,00 / 10,01 zł: sukces / blokada / blokada |
| `test_overdue_loan_blocks_new_borrowing` | w dniu terminu konto aktywne, dzień później blokada |
| `test_block_reasons_lists_all_causes` | `block_reasons` podaje oba powody blokady |
| `test_borrow_with_unknown_ids` | nieznany czytelnik lub egzemplarz → `NotFoundError` |
| `test_rejected_borrow_does_not_change_state` | odrzucone wypożyczenie niczego nie zmienia |
| `test_overdue_loans_report_is_sorted_by_due_date` | raport przeterminowanych jest posortowany |

`test_renewals.py`

| Test | Co sprawdza |
|---|---|
| `test_renewal_extends_from_current_due_date` | przedłużenie liczy się od bieżącego terminu |
| `test_renewal_limit_boundary` | 2 przedłużenia przechodzą, 3. jest odrzucane |
| `test_renewal_on_due_date_is_allowed` | przedłużenie w dniu terminu jest dozwolone |
| `test_overdue_loan_cannot_be_renewed` | po terminie nie można przedłużyć |
| `test_renewal_refused_when_someone_waits` | odmowa, gdy ktoś czeka na tytuł |
| `test_renewal_refused_for_blocked_reader` | odmowa dla zablokowanego konta |
| `test_finished_loan_cannot_be_renewed` | nie można przedłużyć zakończonego wypożyczenia |
| `test_unknown_loan` | nieznane wypożyczenie → `NotFoundError` |

`test_reservations.py`

| Test | Co sprawdza |
|---|---|
| `test_reserve_when_no_copy_available` | rezerwacja, gdy wszystkie egzemplarze są wypożyczone |
| `test_reserve_title_without_any_copies` | rezerwacja tytułu bez egzemplarzy |
| `test_queue_is_fifo` | kolejka według kolejności zgłoszeń |
| `test_reserve_refused_when_copy_on_shelf` | odmowa, gdy egzemplarz stoi na półce |
| `test_duplicate_reservation_refused` | nie można zarezerwować tego samego tytułu dwa razy |
| `test_cannot_reserve_title_you_are_holding` | nie można rezerwować tytułu, który się ma wypożyczony |
| `test_reservation_limit_boundary` | 3 rezerwacje przechodzą, 4. jest odrzucana |
| `test_blocked_reader_cannot_reserve` | zablokowany czytelnik nie rezerwuje |
| `test_reserve_unknown_book_or_reader` | nieznany tytuł lub czytelnik |
| `test_only_first_in_queue_can_collect` | odłożony egzemplarz może odebrać tylko pierwsza osoba |
| `test_reader_with_hold_must_take_the_held_copy` | osoba z odłożonym egzemplarzem musi wziąć właśnie ten egzemplarz |
| `test_collecting_after_deadline_is_refused` | odbiór po terminie jest odrzucany |
| `test_expired_hold_passes_copy_to_next_reader` | po wygaśnięciu egzemplarz przechodzi do następnej osoby |
| `test_expired_hold_without_queue_returns_copy_to_shelf` | bez kolejki egzemplarz wraca na półkę |
| `test_cancel_ready_reservation_passes_copy_on` | anulowanie przekazuje egzemplarz dalej |
| `test_cancel_inactive_reservation_fails` | nie można anulować nieaktywnej rezerwacji |
| `test_queue_position_only_for_waiting` | pozycja w kolejce tylko dla oczekujących |
| `test_new_copy_goes_to_waiting_reader` | nowy egzemplarz trafia do czekającej osoby |
| `test_reservation_of_other_title_does_not_prevent_borrowing` | rezerwacja innego tytułu nie blokuje wypożyczenia |
| `test_hold_of_other_title_does_not_prevent_borrowing` | odłożony egzemplarz innego tytułu nie blokuje wypożyczenia |

`test_returns_and_payments.py`

| Test | Co sprawdza |
|---|---|
| `test_return_on_time_has_no_fine` | zwrot w terminie bez kary |
| `test_late_return_adds_fine_to_balance` | kara dopisana do zadłużenia |
| `test_fines_from_several_loans_accumulate` | kary z kilku wypożyczeń się sumują |
| `test_returning_copy_that_is_not_on_loan_fails` | zwrot niewypożyczonego egzemplarza jest odrzucany |
| `test_return_of_unknown_copy` | nieznany egzemplarz → `NotFoundError` |
| `test_return_with_queue_holds_copy_and_notifies` | zwrot przy kolejce: egzemplarz odłożony, wysłane powiadomienie |
| `test_notification_failure_does_not_break_return` | awaria powiadomień nie przerywa zwrotu |
| `test_partial_payment` | wpłata części długu |
| `test_payment_below_threshold_unblocks_account` | spadek długu poniżej 10 zł odblokowuje konto |
| `test_full_payment_clears_balance` | wpłata całości zeruje dług |
| `test_invalid_payment_is_rejected_without_changes` | błędne kwoty odrzucone, stan bez zmian |
| `test_payment_when_nothing_is_due` | wpłata bez zadłużenia jest odrzucana |

`test_catalog.py`

| Test | Co sprawdza |
|---|---|
| `test_add_book_normalizes_isbn_and_trims_text` | zapis ISBN bez separatorów, usuwanie spacji z tekstu |
| `test_add_book_validates_input` | niepoprawne dane książki są odrzucane |
| `test_title_of_exactly_200_characters_is_accepted` | granica długości tekstu (200 znaków) |
| `test_duplicate_isbn_is_rejected` | nie można dodać dwa razy tego samego ISBN |
| `test_add_copy_creates_available_copies_with_unique_ids` | nowe egzemplarze są dostępne i mają różne numery |
| `test_add_copy_of_unknown_book_fails` | egzemplarz nieistniejącego tytułu |
| `test_register_reader` | rejestracja czytelnika |
| `test_register_reader_validates_input` | niepoprawne dane czytelnika są odrzucane |
| `test_repository_reports_missing_objects` | brakujący obiekt → `NotFoundError` |
| `test_repository_held_copy_requires_ready_reservation` | odłożony egzemplarz tylko dla rezerwacji gotowej do odbioru |
| `test_repository_ready_reservation_lookup_fails_for_copy_not_on_hold` | brak rezerwacji dla nieodłożonego egzemplarza |
| `test_identifiers_are_numbered_per_prefix` | osobna numeracja `EGZ-`, `CZ-`, `WYP-`, `REZ-` |
| `test_fixed_clock_moves_only_forward` | zegar testowy nie cofa się w czasie |
| `test_system_clock_returns_today` | zegar systemowy zwraca dzisiejszą datę |
| `test_service_has_sensible_defaults` | `LibraryService()` bez argumentów ma sensowne ustawienia |
| `test_in_memory_notifier_filters_by_reader` | `messages_for` zwraca wiadomości jednego czytelnika |

### Testy akceptacyjne (`test_acceptance.py`)

| Test | Scenariusz |
|---|---|
| `test_s1_student_borrows_renews_and_returns_on_time` | wypożyczenie, przedłużenie po 25 dniach, zwrot 50. dnia → brak kary |
| `test_s2_late_return_fine_and_payment` | zwrot 10 dni po terminie → kara 5 zł, wpłata zeruje dług |
| `test_s3_reservation_queue_with_uncollected_hold` | kolejka: odmowa przedłużenia, nieodebrany egzemplarz przechodzi do następnej osoby |
| `test_s4_long_overdue_blocks_account_until_paid` | 180 dni przetrzymania → blokada, kara 30 zł, odblokowanie po spadku długu poniżej 10 zł |
| `test_demo_output` | demonstracja wypisuje oczekiwany tekst |
| `test_demo_runs_as_module` | działa polecenie `python -m library_lending` |

### Testy oparte na własnościach (`test_properties.py`, Hypothesis)

| Test | Własność |
|---|---|
| `test_fine_is_never_negative_and_never_above_cap` | kara zawsze w przedziale 0–30 zł |
| `test_fine_is_monotonic_in_delay` | dłuższe spóźnienie nigdy nie daje mniejszej kary |
| `test_fine_is_linear_below_cap` | do limitu kara rośnie o 0,50 zł dziennie |
| `test_generated_isbn13_is_valid` | ISBN z wyliczoną cyfrą kontrolną jest poprawny |
| `test_isbn13_detects_every_single_digit_error` | zmiana dowolnej jednej cyfry jest wykrywana |
| `test_isbn_validator_never_crashes` | walidator nie wywraca się na żadnym tekście |
| `test_parse_money_returns_cents_or_raises_domain_error` | kwota w groszach albo `InvalidPaymentError` |
| `TestLibraryStateMachine` | test stanowy — opis niżej |

Test stanowy (klasa `LibraryMachine`) wykonuje 150 losowych sekwencji po 40 operacji na małej bibliotece.
Operacje: `add_copy`, `borrow`, `return_copy`, `renew`, `reserve`, `cancel`, `pay`, `time_passes`. Jeśli operacja
zostanie odrzucona, stan musi pozostać bez zmian. Po każdym kroku sprawdzane są niezmienniki:

* `i1_copy_status_matches_loans` — egzemplarz jest wypożyczony wtedy i tylko wtedy, gdy ma jedno aktywne wypożyczenie,
* `i2_loan_limits_respected` — nikt nie przekracza limitu wypożyczeń,
* `i3_balances_non_negative` — zadłużenie nigdy nie jest ujemne i jest liczone w groszach,
* `i4_no_copy_on_shelf_while_someone_waits` — gdy ktoś czeka na tytuł, żaden egzemplarz nie stoi na półce,
* `i5_held_copies_match_ready_reservations` — każdy odłożony egzemplarz ma dokładnie jedną gotową rezerwację,
* `i6_renewals_within_limit` — liczba przedłużeń nie przekracza limitu.

### Test wydajnościowy (`test_performance.py`)

`test_2000_operations_on_large_catalog_under_one_second` — 1000 wypożyczeń i 1000 zwrotów na katalogu
10 000 egzemplarzy i 1000 czytelników musi trwać krócej niż 1 s (wynik: ok. 7 ms).

## Narzędzia jakości

| Narzędzie | Co sprawdza | Próg | Wynik | Raport |
|---|---|---|---|---|
| pytest | testy | wszystkie zaliczone | 198 / 198 | `raporty/pytest.txt` |
| pytest-cov | pokrycie kodu testami | ≥ 90% instrukcji, ≥ 85% gałęzi | 100% / 100% | `raporty/pokrycie.txt` |
| mutmut 2.5.1 | testy mutacyjne | ≥ 80% wykrytych błędów | 87,0% (361 z 415) | `raporty/mutmut.txt` |
| pylint | jakość kodu | ≥ 9,0 / 10 | 10,00 / 10 | `raporty/pylint.txt` |
| flake8 | styl kodu | 0 uwag | 0 | `raporty/flake8.txt` |
| mypy (`--strict`) | typy | 0 błędów | 0 | `raporty/mypy.txt` |
| radon, xenon | złożoność i utrzymywalność | złożoność funkcji ≤ 10 | średnio 2,1, najwyżej 8 | `raporty/radon_cc.txt`, `raporty/radon_mi.txt` |
| bandit | bezpieczeństwo kodu | 0 problemów | 0 | `raporty/bandit.txt` |

Wygenerowanie wszystkich raportów od nowa:

```bash
./scripts/generuj_raporty.sh
```

Testy mutacyjne (ok. 15 minut, uruchamiane lokalnie):

```bash
pip install -e ".[mutacje]"
./scripts/generuj_raporty.sh --mutmut
```

Skrypt `scripts/mutmut_runner.sh` poprawia sposób, w jaki mutmut odczytuje wynik testów — bez niego część
wykrytych błędów była liczona jako niewykryta.

## Ciągła integracja

Przy każdej zmianie GitHub Actions (`.github/workflows/ci.yml`) uruchamia na Pythonie 3.9, 3.12 i 3.13:
testy z pomiarem pokrycia (próg 90%), flake8, pylint (próg 9,0), mypy, xenon i bandit.
