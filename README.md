# System wypożyczeń biblioteki — projekt zarządzania jakością

![CI](https://github.com/natalianykiel/projekt_jakosc/actions/workflows/ci.yml/badge.svg)

Projekt zaliczeniowy z przedmiotu **Jakość oprogramowania** (Uniwersytet Łódzki).
Autorka: **Natalia Nykiel**.

Dokument opisuje system, wymagania jakościowe, kryteria akceptacji, rejestr ryzyk, plan testów,
wyniki testów i wnioski. Implementacja w Pythonie, testy automatyczne i raporty z narzędzi
są częścią repozytorium.

**Spis treści:**
[1. Opis systemu](#1-opis-systemu) ·
[2. Wymagania jakościowe](#2-wymagania-jakościowe) ·
[3. Kryteria akceptacji](#3-kryteria-akceptacji) ·
[4. Rejestr ryzyk](#4-rejestr-ryzyk) ·
[5. Plan testów](#5-plan-testów) ·
[6. Realizacja i wyniki testów](#6-realizacja-i-wyniki-testów) ·
[7. Wnioski](#7-wnioski) ·
[8. Uzasadnienie decyzji](#8-uzasadnienie-kluczowych-decyzji) ·
[9. Uruchomienie](#9-jak-uruchomić)

---

## 1. Opis systemu

### 1.1 Cel systemu
System obsługuje **wypożyczenia w bibliotece uczelnianej**: katalog tytułów i egzemplarzy,
wypożyczenia i zwroty, przedłużenia, kolejkę rezerwacji, naliczanie kar za przetrzymanie
oraz wpłaty. Celem jest egzekwowanie regulaminu bez pomyłek. Chodzi o to, żeby czytelnik nie
dostał niesłusznej kary albo blokady, a egzemplarz nie „zginął” w systemie.

### 1.2 Główni użytkownicy
| Użytkownik | Rola |
|---|---|
| **Bibliotekarz** | Wykonuje operacje: wypożycza, przyjmuje zwroty, rezerwacje, wpłaty, przegląda listę przetrzymanych książek. |
| **Czytelnik — student** | Wypożycza do 5 książek na 30 dni; dostaje powiadomienia o odłożonych egzemplarzach. |
| **Czytelnik — pracownik uczelni** | Wypożycza do 10 książek na 60 dni. |
| **Administrator** | Ustala parametry regulaminu (`LendingPolicy`) — limity, terminy, stawki kar. |

### 1.3 Podstawowy sposób działania — reguły biznesowe
| ID | Reguła |
|---|---|
| RB-01 | **Limit wypożyczeń:** student 5, pracownik 10. Czytelnik nie może mieć dwóch egzemplarzy tego samego tytułu. |
| RB-02 | **Termin zwrotu** = data wypożyczenia + 30 dni (student) / 60 dni (pracownik). |
| RB-03 | **Blokada konta**, gdy nieopłacone kary ≥ 10,00 zł **lub** czytelnik przetrzymuje książkę. Zablokowany czytelnik nie wypożycza, nie przedłuża, nie rezerwuje. |
| RB-04 | **Kara:** 0,50 zł za każdy dzień po terminie (zwrot w dniu terminu — bez kary), maks. 30,00 zł za jedno wypożyczenie. |
| RB-05 | **Przedłużenie** o 30 dni od bieżącego terminu, maks. 2 razy; niedozwolone, gdy wypożyczenie jest przeterminowane, gdy ktoś czeka na tytuł lub gdy konto jest zablokowane. |
| RB-06 | **Rezerwacja** tylko, gdy żaden egzemplarz nie stoi na półce; maks. 3 aktywne rezerwacje; jedna rezerwacja tytułu na osobę; nie można rezerwować tytułu, który się ma wypożyczony. Kolejka FIFO. |
| RB-07 | **Odbiór rezerwacji:** zwrócony (lub nowo dodany) egzemplarz jest odkładany dla pierwszej osoby z kolejki na 3 dni i czytelnik dostaje powiadomienie. Wydać go można tylko tej osobie. Po terminie rezerwacja wygasa, a egzemplarz przechodzi do kolejnej osoby lub wraca na półkę. |
| RB-08 | **Wpłata:** kwota > 0, nie większa niż zadłużenie, najwyżej 2 miejsca po przecinku; `float` odrzucany. |
| RB-09 | **Walidacja danych:** ISBN-10/ISBN-13 z poprawną cyfrą kontrolną, niepuste pola tekstowe (maks. 200 znaków). |
| RB-10 | **Atomowość:** odrzucona operacja nie zmienia stanu systemu. |

### 1.4 Architektura
```mermaid
flowchart LR
    B([Bibliotekarz]) --> S[LibraryService<br/>operacje i reguły]
    S --> P[LendingPolicy<br/>parametry regulaminu]
    S --> R[InMemoryRepository<br/>dane + indeksy]
    S --> C[Clock<br/>bieżąca data]
    S --> N[Notifier<br/>powiadomienia]
    S --> V[isbn / money<br/>walidacja]
```
| Moduł | Odpowiedzialność |
|---|---|
| `service.py` | Fasada z operacjami: `borrow`, `return_copy`, `renew`, `reserve`, `cancel_reservation`, `expire_uncollected_holds`, `pay_fine`, `overdue_loans`, … |
| `policy.py` | Wszystkie parametry regulaminu w jednym miejscu + obliczanie terminów i kar. |
| `models.py` | Klasy danych: `Book`, `Copy`, `Reader`, `Loan`, `Reservation` i ich stany. |
| `repository.py` | Przechowywanie danych w pamięci z indeksami (szybkie wyszukiwanie). |
| `clock.py`, `notifications.py` | Wstrzykiwane zależności (zegar, powiadomienia) — umożliwiają testowanie. |
| `isbn.py`, `money.py`, `errors.py` | Walidacja ISBN, operacje na kwotach (`Decimal`), wyjątki domenowe. |

Stany egzemplarza i rezerwacji (podstawa testów przejść stanów):
```mermaid
stateDiagram-v2
    direction LR
    state "Dostępny" as AVAILABLE
    state "Wypożyczony" as ON_LOAN
    state "Odłożony" as ON_HOLD
    [*] --> AVAILABLE: dodanie (brak kolejki)
    [*] --> ON_HOLD: dodanie (ktoś czeka)
    AVAILABLE --> ON_LOAN: wypożyczenie
    ON_LOAN --> AVAILABLE: zwrot (brak kolejki)
    ON_LOAN --> ON_HOLD: zwrot (ktoś czeka)
    ON_HOLD --> ON_LOAN: wypożyczenie przez rezerwującego
    ON_HOLD --> ON_HOLD: wygaśnięcie lub anulowanie, kolejna osoba
    ON_HOLD --> AVAILABLE: wygaśnięcie lub anulowanie (brak kolejki)
```
```mermaid
stateDiagram-v2
    direction LR
    state "Oczekuje" as WAITING
    state "Gotowa do odbioru" as READY
    state "Zrealizowana" as FULFILLED
    state "Anulowana" as CANCELLED
    state "Wygasła" as EXPIRED
    [*] --> WAITING: rezerwacja
    WAITING --> READY: egzemplarz odłożony
    WAITING --> CANCELLED: anulowanie
    READY --> FULFILLED: wypożyczenie
    READY --> CANCELLED: anulowanie
    READY --> EXPIRED: brak odbioru w 3 dni
```

**Zakres i ograniczenia prototypu:** dane w pamięci (bez bazy danych), brak interfejsu
graficznego i uwierzytelniania, praca jednowątkowa. Ograniczenia te zostały ujęte w rejestrze
ryzyk (RZ-09, RZ-12).

---

## 2. Wymagania jakościowe
Wymagania opisano według modelu jakości produktu **ISO/IEC 25010**.

| ID | Charakterystyka (ISO/IEC 25010) | Wymaganie | Dlaczego istotne |
|---|---|---|---|
| WJ-01 | Przydatność funkcjonalna — poprawność | System realizuje reguły RB-01…RB-10 bez odstępstw. | Błąd oznacza niesłuszną karę, blokadę albo wydanie książki komuś, kto nie powinien jej dostać. |
| WJ-02 | Przydatność funkcjonalna — dokładność obliczeń | Kary i wpłaty liczone dokładnie do 1 grosza. | Chodzi o pieniądze czytelników — każda rozbieżność to reklamacja. |
| WJ-03 | Niezawodność — odporność na błędy, integralność danych | Stan zawsze spójny; odrzucona operacja niczego nie zmienia; awaria powiadomień nie przerywa operacji. | System jest jedynym źródłem wiedzy o tym, gdzie są egzemplarze. |
| WJ-04 | Utrzymywalność — testowalność, analizowalność, modyfikowalność | Kod prosty, otypowany, z wysokim pokryciem testami; parametry regulaminu w jednym miejscu. | Regulamin biblioteki zmienia się — zmiany muszą być tanie i bezpieczne. |
| WJ-05 | Efektywność wykonania — zachowanie w czasie | Operacje natychmiastowe także przy dużym katalogu. | Obsługa czytelnika przy ladzie nie może czekać. |
| WJ-06 | Zdolność interakcji (użyteczność) — ochrona przed błędami użytkownika | Walidacja danych i komunikaty po polsku z konkretnym powodem odmowy. | Bibliotekarz musi umieć wyjaśnić czytelnikowi, dlaczego operacja się nie udała. |
| WJ-07 | Bezpieczeństwo — integralność | Brak znanych słabości w kodzie; błędne dane nie mogą zepsuć stanu. | Ochrona przed nadużyciami i błędami wprowadzania. |

---

## 3. Kryteria akceptacji
Mierzalne warunki, po których spełnieniu uznaje się wymagania za spełnione. Wynik każdego
kryterium podano w [sekcji 6](#6-realizacja-i-wyniki-testów).

| ID | Wymaganie | Kryterium (mierzalne) | Weryfikacja |
|---|---|---|---|
| KA-01 | WJ-01 | 100% testów (jednostkowych, integracyjnych, akceptacyjnych S1–S4) kończy się sukcesem. | `pytest` |
| KA-02 | WJ-01 | Każda reguła RB-01…RB-10 ma ≥ 1 test pozytywny i ≥ 1 negatywny. | macierz śledzenia (5.6) |
| KA-03 | WJ-02 | 0 rozbieżności w tabeli wartości brzegowych kar (11 przypadków); własności: 0 ≤ kara ≤ 30 zł, kara niemalejąca w czasie, liniowa do 60 dni. | `pytest`, Hypothesis |
| KA-04 | WJ-03 | Niezmienniki I1–I6 prawdziwe po każdym kroku w 150 losowych sekwencjach po 40 operacji; każda odrzucona operacja zostawia identyczny stan. | Hypothesis (test stanowy) |
| KA-05 | WJ-03 | Wyjątek w kanale powiadomień nie przerywa zwrotu (zwrot zapisany, błąd w logu). | `pytest` + `unittest.mock` |
| KA-06 | WJ-04 | Pokrycie instrukcji ≥ 90% i gałęzi ≥ 85%. | `pytest-cov` |
| KA-07 | WJ-04 | Testy mutacyjne: ≥ 80% mutantów zabitych. | `mutmut` |
| KA-08 | WJ-04 | `pylint` ≥ 9,0/10; `flake8` 0 uwag; złożoność cyklomatyczna każdej funkcji ≤ 10 (ranga A–B); indeks utrzymywalności każdego modułu — ranga A. | `pylint`, `flake8`, `radon`, `xenon` |
| KA-09 | WJ-04 | `mypy --strict`: 0 błędów. | `mypy` |
| KA-10 | WJ-05 | 2 000 operacji (wypożyczenia + zwroty) na katalogu 10 000 egzemplarzy i 1 000 czytelników < 1 s. | test wydajnościowy |
| KA-11 | WJ-06 | Każda odmowa zgłasza dedykowany wyjątek z komunikatem po polsku podającym powód; testy sprawdzają treść komunikatów. | `pytest.raises(..., match=...)` |
| KA-12 | WJ-07 | `bandit`: 0 problemów; błędny ISBN, kwota lub pusty tekst są odrzucane. | `bandit`, testy walidacji |

---

## 4. Rejestr ryzyk
Skala: **P** — prawdopodobieństwo (1–5), **S** — skutek (1–5), **R = P × S**.
Priorytet: **wysoki** R ≥ 12, **średni** 6–11, **niski** ≤ 5. Ryzyka posortowano malejąco wg R.

| ID | Ryzyko | P | S | R | Priorytet | Postępowanie (strategia → działania) | Weryfikacja | Ryzyko rezydualne |
|---|---|---|---|---|---|---|---|---|
| RZ-01 | Błędne naliczenie kary (zaokrąglenia `float`, pomyłka o 1 dzień, brak limitu) | 4 | 4 | **16** | Wysoki | Redukcja → `Decimal` i zaokrąglanie do grosza, odrzucanie `float`, jawna definicja dnia spóźnienia, testy wartości brzegowych i własności | `test_policy_and_money.py`, `test_properties.py` | Niskie |
| RZ-02 | Niespójny stan (egzemplarz wypożyczony dwa razy, odłożony bez rezerwacji, „zgubiony”) | 3 | 5 | **15** | Wysoki | Redukcja → zasada „najpierw walidacja, potem zmiana”, niezmienniki I1–I6 w teście stanowym, testy atomowości | `TestLibraryStateMachine` | Niskie |
| RZ-03 | Błędy kolejki rezerwacji (pominięcie osoby, odłożenie, które nie wygasa, egzemplarz na półce mimo kolejki) | 3 | 4 | **12** | Wysoki | Redukcja → kolejka FIFO, testy przejść stanów, niezmienniki I4–I5, scenariusz S3 | `test_reservations.py`, `test_acceptance.py` | Niskie |
| RZ-04 | Niejednoznaczne wymagania (np. czy zwrot w dniu terminu jest spóźniony?) | 4 | 3 | **12** | Wysoki | Unikanie → reguły RB-01…RB-10 spisane jawnie i zakodowane jako testy (specyfikacja przez przykłady) | wszystkie testy | Niskie |
| RZ-05 | Wycieki danych osobowych czytelników (RODO), brak uwierzytelniania | 2 | 5 | 10 | Średni | Akceptacja w prototypie (dane tylko w pamięci, minimalny zakres) → przed wdrożeniem: kontrola dostępu, szyfrowanie, dziennik audytu | poza zakresem | Średnie |
| RZ-06 | Błędy dat (granice dni, koniec roku, rok przestępny) | 3 | 3 | 9 | Średni | Redukcja → wyłącznie daty bez godzin, wstrzykiwany zegar, testy granic | `test_policy_and_money.py`, `test_borrowing.py` | Niskie |
| RZ-07 | Obejście reguł (nieskończone przedłużanie, wypożyczanie mimo blokady, przekroczenie limitu) | 3 | 3 | 9 | Średni | Redukcja → tablice decyzyjne, wartości brzegowe limitów, niezmienniki I2 i I6 | `test_borrowing.py`, `test_renewals.py` | Niskie |
| RZ-08 | Regresje i spadek jakości kodu przy dalszym rozwoju | 3 | 3 | 9 | Średni | Redukcja → CI (GitHub Actions) przy każdym pushu: testy, pokrycie, pylint, mypy, xenon, bandit | `.github/workflows/ci.yml` | Niskie |
| RZ-09 | Testy dają fałszywe poczucie bezpieczeństwa (wysokie pokrycie, słabe asercje) | 3 | 3 | 9 | Średni | Redukcja → testy mutacyjne, asercje na stanie i treści komunikatów | `mutmut` | Niskie |
| RZ-10 | Awaria usługi powiadomień przerywa zwrot | 2 | 4 | 8 | Średni | Redukcja → izolacja błędów powiadomień + logowanie | `test_notification_failure_does_not_break_return` | Niskie (brak ponawiania — zaakceptowane) |
| RZ-11 | Współbieżność — dwóch bibliotekarzy wydaje ten sam egzemplarz jednocześnie | 2 | 4 | 8 | Średni | Akceptacja w prototypie (jeden wątek) → przy wdrożeniu transakcje bazy danych | poza zakresem | Średnie |
| RZ-12 | Niska wydajność przy dużym katalogu | 2 | 2 | 4 | Niski | Redukcja → indeksy w repozytorium, test wydajnościowy | `test_performance.py` | Niskie |

---

## 5. Plan testów

### 5.1 Co będzie testowane
* Wszystkie operacje `LibraryService` i reguły RB-01…RB-10.
* Obliczenia: terminy, kary, kwoty, cyfry kontrolne ISBN.
* Spójność stanu (niezmienniki) i atomowość operacji.
* Odporność na awarię powiadomień, wydajność, jakość statyczna kodu.

**Poza zakresem:** interfejs użytkownika, baza danych, współbieżność, bezpieczeństwo
infrastruktury (prototyp ich nie zawiera — patrz RZ-05, RZ-11).

### 5.2 Rodzaje testów
| Rodzaj | Cel | Narzędzie | Pliki |
|---|---|---|---|
| Jednostkowe | Pojedyncze funkcje: ISBN, kwoty, polityka kar i terminów, model | `pytest` | `test_isbn.py`, `test_policy_and_money.py`, `test_models.py` |
| Integracyjne | Serwis + repozytorium + zegar + powiadomienia (mock) | `pytest`, `unittest.mock` | `test_catalog.py`, `test_borrowing.py`, `test_returns_and_payments.py`, `test_renewals.py`, `test_reservations.py` |
| Akceptacyjne | Historyjki użytkownika S1–S4 (Given/When/Then) | `pytest` | `test_acceptance.py` |
| Oparte na własnościach | Własności obliczeń na losowych danych + test stanowy z niezmiennikami | Hypothesis | `test_properties.py` |
| Wydajnościowy | Czas operacji na dużym katalogu | `pytest` + `time.perf_counter` | `test_performance.py` |
| Mutacyjne | Ocena skuteczności testów | `mutmut` 2.5 | `scripts/mutmut_runner.sh` |
| Analiza statyczna | Styl, typy, złożoność, bezpieczeństwo | `flake8`, `pylint`, `mypy`, `radon`, `xenon`, `bandit` | — |
| Regresyjne (CI) | Wszystko powyżej (poza mutacyjnymi) przy każdym pushu, Python 3.9/3.12/3.13 | GitHub Actions | `.github/workflows/ci.yml` |

### 5.3 Techniki projektowania testów
* **Klasy równoważności** — np. ISBN: poprawny ISBN-13 / ISBN-10 / z „X” / zła cyfra kontrolna / zła długość / znaki spoza ASCII.
* **Wartości brzegowe** — kara (−1, 0, 1, 59, 60, 61 dni), próg blokady (9,99 / 10,00 / 10,01 zł), limit wypożyczeń (5./6.), przedłużeń (2./3.), rezerwacji (3./4.), termin odbioru (3./4. dzień), długość tytułu (200/201 znaków).
* **Tablica decyzyjna** — warunki wypożyczenia (poniżej) i przedłużenia.
* **Przejścia stanów** — diagramy z sekcji 1.4: każde przejście ma test, również niedozwolone (np. ponowny zwrot, anulowanie anulowanej rezerwacji).
* **Testy oparte na własnościach** — zamiast pojedynczych przykładów: „dla każdej daty kara ∈ [0; 30]”, „każda zmiana jednej cyfry ISBN-13 jest wykrywana”.
* **Specyfikacja przez przykłady** — scenariusze akceptacyjne S1–S4.

**Tablica decyzyjna — wypożyczenie egzemplarza:**

| Warunek \ Reguła | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|
| Konto zablokowane | T | N | N | N | N | N | N | N | N |
| Limit osiągnięty | – | T | N | N | N | N | N | N | N |
| Ma już ten tytuł | – | – | T | N | N | N | N | N | N |
| Stan egzemplarza | – | – | – | wypożyczony | odłożony dla innego | odłożony dla niego, po terminie | odłożony dla niego, w terminie | dostępny, ale dla czytelnika odłożono inny egz. | dostępny |
| **Wynik** | `ReaderBlocked` | `LoanLimitExceeded` | `CopyNotAvailable` | `CopyNotAvailable` | `CopyNotAvailable` | `CopyNotAvailable` | **wypożyczenie** + rezerwacja zrealizowana | `CopyNotAvailable` | **wypożyczenie** |

### 5.4 Przykładowe przypadki testowe i oczekiwane wyniki
| ID | Dane / warunki wstępne | Kroki | Oczekiwany wynik | Test |
|---|---|---|---|---|
| TC-01 | Student, dostępny egzemplarz, 03.03.2025 | wypożycz | Wypożyczenie WYP-1, termin 02.04.2025, egzemplarz „wypożyczony” | `test_borrow_creates_loan_and_marks_copy` |
| TC-02 | Student z 5 wypożyczeniami | wypożycz 6. egzemplarz | `LoanLimitExceededError`, egzemplarz dalej dostępny | `test_loan_limit_boundary` |
| TC-03 | Saldo 9,99 / 10,00 / 10,01 zł | wypożycz | sukces / blokada / blokada | `test_block_threshold_on_borrow` |
| TC-04 | Wypożyczenie z terminem T | sprawdź blokadę w dniu T i T+1 | T — konto aktywne; T+1 — blokada „przetrzymane egzemplarze” | `test_overdue_loan_blocks_new_borrowing` |
| TC-05 | Termin T | zwrot w T, T+1, T+60, T+61 | kara 0,00 / 0,50 / 30,00 / 30,00 zł | `test_fine_boundary_values` |
| TC-06 | Termin 28.02.2024 (rok przestępny) | zwrot 01.03.2024 | 2 dni → 1,00 zł | `test_fine_counts_calendar_days_across_leap_day` |
| TC-07 | Aktywne wypożyczenie | przedłuż 3 razy | 2× sukces (termin +60 dni), 3. — `RenewalNotAllowedError`, stan bez zmian | `test_renewal_limit_boundary` |
| TC-08 | Ktoś zarezerwował tytuł | przedłuż | odmowa „czekają inni czytelnicy” | `test_renewal_refused_when_someone_waits` |
| TC-09 | Egzemplarz na półce | zarezerwuj | odmowa „dostępny na półce” | `test_reserve_refused_when_copy_on_shelf` |
| TC-10 | Kolejka: 1 osoba | zwrot | egzemplarz „odłożony”, rezerwacja „gotowa”, termin odbioru +3 dni, 1 powiadomienie | `test_return_with_queue_holds_copy_and_notifies` |
| TC-11 | Kolejka: 2 osoby, egzemplarz odłożony | upływ 4 dni + zadanie dzienne | rezerwacja 1. osoby „wygasła”, egzemplarz odłożony dla 2. osoby, oba powiadomienia | `test_expired_hold_passes_copy_to_next_reader` |
| TC-12 | Dług 12,00 zł | wpłać 0 / −1 / 12,01 / 1,001 / `1.5` (float) | `InvalidPaymentError`, stan bez zmian | `test_invalid_payment_is_rejected_without_changes` |
| TC-13 | ISBN z „²” lub cyframi arabskimi | waliduj | odrzucony (choć `str.isdigit()` zwraca dla nich `True`) | `test_invalid_isbn_is_rejected` |
| TC-14 | Kanał powiadomień rzuca wyjątek | zwrot przy kolejce | zwrot zapisany, błąd zalogowany | `test_notification_failure_does_not_break_return` |
| TC-15 | Losowe sekwencje 40 operacji | 150 przebiegów | niezmienniki I1–I6 zawsze prawdziwe, odrzucone operacje nie zmieniają stanu | `TestLibraryStateMachine` |
| TC-16 | 10 000 egz., 1 000 czytelników | 1 000 wypożyczeń + 1 000 zwrotów | czas < 1 s | `test_2000_operations_on_large_catalog_under_one_second` |

**Niezmienniki sprawdzane w teście stanowym:**
I1 — egzemplarz jest „wypożyczony” ⇔ ma dokładnie jedno aktywne wypożyczenie;
I2 — nikt nie przekracza limitu wypożyczeń;
I3 — zadłużenie ≥ 0 i wyrażone w groszach;
I4 — jeśli ktoś czeka na tytuł, żaden jego egzemplarz nie stoi na półce;
I5 — egzemplarz „odłożony” ⇔ wskazuje na niego dokładnie jedna rezerwacja „gotowa”;
I6 — liczba przedłużeń ≤ 2.

### 5.5 Kryteria wejścia i zakończenia testów
* **Wejście:** kod kompiluje się, reguły RB spisane, środowisko z `pip install -e ".[dev]"`.
* **Zakończenie:** spełnione wszystkie kryteria KA-01…KA-12; brak otwartych defektów o wysokim priorytecie.

### 5.6 Macierz śledzenia (reguła → testy)
| Reguła | Testy pozytywne | Testy negatywne |
|---|---|---|
| RB-01 | `test_loan_limit_boundary` (5./10. wypożyczenie), `test_returning_one_book_frees_a_slot` | `test_loan_limit_boundary` (6./11.), `test_second_copy_of_same_title_is_refused` |
| RB-02 | `test_borrow_creates_loan_and_marks_copy`, `test_employee_gets_60_days`, `test_due_date_crosses_year_boundary` | `test_policy_rejects_invalid_configuration` |
| RB-03 | `test_block_threshold_on_borrow[9.99]`, `test_payment_below_threshold_unblocks_account` | `test_block_threshold_on_borrow[10.00]`, `test_overdue_loan_blocks_new_borrowing`, `test_renewal_refused_for_blocked_reader`, `test_blocked_reader_cannot_reserve` |
| RB-04 | `test_late_return_adds_fine_to_balance`, `test_fines_from_several_loans_accumulate` | `test_fine_boundary_values` (0 dni, limit), `test_return_on_time_has_no_fine` |
| RB-05 | `test_renewal_extends_from_current_due_date`, `test_renewal_on_due_date_is_allowed` | `test_renewal_limit_boundary`, `test_overdue_loan_cannot_be_renewed`, `test_renewal_refused_when_someone_waits`, `test_finished_loan_cannot_be_renewed` |
| RB-06 | `test_reserve_when_no_copy_available`, `test_queue_is_fifo` | `test_reserve_refused_when_copy_on_shelf`, `test_duplicate_reservation_refused`, `test_reservation_limit_boundary`, `test_cannot_reserve_title_you_are_holding` |
| RB-07 | `test_return_with_queue_holds_copy_and_notifies`, `test_expired_hold_passes_copy_to_next_reader`, `test_new_copy_goes_to_waiting_reader` | `test_only_first_in_queue_can_collect`, `test_collecting_after_deadline_is_refused`, `test_reader_with_hold_must_take_the_held_copy` |
| RB-08 | `test_partial_payment`, `test_full_payment_clears_balance` | `test_invalid_payment_is_rejected_without_changes`, `test_parse_money_rejects_invalid_amounts` |
| RB-09 | `test_valid_isbn_is_accepted`, `test_add_book_normalizes_isbn_and_trims_text` | `test_invalid_isbn_is_rejected`, `test_add_book_validates_input`, `test_duplicate_isbn_is_rejected` |
| RB-10 | `TestLibraryStateMachine` (każda operacja) | `test_rejected_borrow_does_not_change_state` i inne testy z `snapshot()` |

---

## 6. Realizacja i wyniki testów
Środowisko: macOS, Python 3.9.6, pytest 8.4, Hypothesis 6.141, coverage 7.10, mutmut 2.5.1.
CI powtarza testy na Ubuntu z Pythonem 3.9, 3.12 i 3.13.
Pełne wyniki narzędzi są w katalogu [`raporty/`](raporty/).

### 6.1 Podsumowanie
**Wszystkie kryteria akceptacji zostały spełnione.**

| Kryterium | Próg | Wynik | Status | Raport |
|---|---|---|---|---|
| KA-01 testy | 100% zaliczonych | **198 / 198** (96 jednostkowych, 87 integracyjnych, 6 akceptacyjnych, 8 opartych na własnościach, 1 wydajnościowy), czas ok. 2,5 s | ✅ | [`pytest.txt`](raporty/pytest.txt), [`junit.xml`](raporty/junit.xml) |
| KA-02 śledzenie reguł | każda RB: test + i − | 10 / 10 reguł (macierz 5.6) | ✅ | sekcja 5.6 |
| KA-03 dokładność kar | 0 rozbieżności | 0 rozbieżności (11 wartości brzegowych + 3 własności × 150 przykładów) | ✅ | [`pytest.txt`](raporty/pytest.txt) |
| KA-04 integralność | I1–I6 zawsze prawdziwe | 150 sekwencji × 40 operacji — 0 naruszeń, 0 zmian stanu po odrzuconej operacji | ✅ | `TestLibraryStateMachine` |
| KA-05 odporność na awarię powiadomień | zwrot zapisany | zwrot zapisany, błąd w logu | ✅ | `test_notification_failure_does_not_break_return` |
| KA-06 pokrycie | ≥ 90% instrukcji, ≥ 85% gałęzi | **100%** instrukcji (534/534), **100%** gałęzi (104/104) | ✅ | [`pokrycie.txt`](raporty/pokrycie.txt) |
| KA-07 testy mutacyjne | ≥ 80% | **87,0%** (361/415) — w 1. przebiegu 74,0% | ✅ | [`mutmut.txt`](raporty/mutmut.txt) |
| KA-08 utrzymywalność | pylint ≥ 9,0; CC ≤ 10; MI = A | pylint **10,00/10**; flake8 0 uwag; CC średnio 2,1 (A), maks. 8 (B); MI: 11/11 modułów A | ✅ | [`pylint.txt`](raporty/pylint.txt), [`radon_cc.txt`](raporty/radon_cc.txt), [`radon_mi.txt`](raporty/radon_mi.txt) |
| KA-09 typowanie | 0 błędów | `mypy --strict`: 0 błędów w 11 plikach | ✅ | [`mypy.txt`](raporty/mypy.txt) |
| KA-10 wydajność | < 1 s | **ok. 7 ms** dla 2 000 operacji (> 100× poniżej limitu) | ✅ | [`wydajnosc.txt`](raporty/wydajnosc.txt) |
| KA-11 komunikaty | dedykowany wyjątek + powód | 10 klas wyjątków; treść komunikatów sprawdzana w testach (`match=`) | ✅ | testy |
| KA-12 bezpieczeństwo | bandit: 0 problemów | 0 problemów (wszystkie poziomy) | ✅ | [`bandit.txt`](raporty/bandit.txt) |

### 6.2 Przykładowe wykonane testy
Fragment raportu `pytest -v` (scenariusze akceptacyjne, test stanowy, test wydajnościowy):
```text
tests/test_acceptance.py::test_s1_student_borrows_renews_and_returns_on_time PASSED
tests/test_acceptance.py::test_s2_late_return_fine_and_payment PASSED
tests/test_acceptance.py::test_s3_reservation_queue_with_uncollected_hold PASSED
tests/test_acceptance.py::test_s4_long_overdue_blocks_account_until_paid PASSED
tests/test_policy_and_money.py::test_fine_boundary_values[0-0.00] PASSED
tests/test_policy_and_money.py::test_fine_boundary_values[1-0.50] PASSED
tests/test_policy_and_money.py::test_fine_boundary_values[60-30.00] PASSED
tests/test_policy_and_money.py::test_fine_boundary_values[61-30.00] PASSED
tests/test_properties.py::TestLibraryStateMachine::runTest PASSED
tests/test_performance.py::test_2000_operations_on_large_catalog_under_one_second PASSED
============================= 198 passed in 2.36s ==============================
```

Przykład — scenariusz S3 (kolejka rezerwacji, `tests/test_acceptance.py`):
1. A wypożycza jedyny egzemplarz; B i C rezerwują tytuł → kolejka [B, C].
2. A próbuje przedłużyć → `RenewalNotAllowedError: Na ten tytuł czekają inni czytelnicy.`
3. A oddaje egzemplarz → odłożony dla B (rezerwacja „gotowa do odbioru”), B dostaje powiadomienie.
4. Mijają 4 dni, B nie odbiera → zadanie dzienne: rezerwacja B „wygasła”, egzemplarz odłożony dla C.
5. C wypożycza → rezerwacja C „zrealizowana”, egzemplarz „wypożyczony”. **Wynik: zgodny z oczekiwanym.**

Wynik demonstracji `python -m library_lending`:
```text
[2025-10-01] Anna Kowalska wypożycza EGZ-1, termin zwrotu 2025-10-31
[2025-10-01] Piotr Nowak rezerwuje tytuł (REZ-1)
[2025-10-01] Przedłużenie odrzucone: Na ten tytuł czekają inni czytelnicy.
[2025-11-05] Zwrot po terminie — kara 2.50 zł
[2025-11-05] Powiadomienie dla Piotr Nowak: Egzemplarz EGZ-1 („Inżynieria oprogramowania”) czeka na odbiór do 2025-11-08.
[2025-11-05] Anna Kowalska wpłaca 2.50 zł, pozostało 0.00 zł
```

### 6.3 Testy mutacyjne
Mutmut wprowadza do kodu drobne błędy (np. `<` → `<=`, `and` → `or`, zmiana stałej)
i sprawdza, czy testy je wykryją. Mutant „zabity” to błąd wykryty przez testy.

| Przebieg | Mutanty | Wykryte | Przeżyły | Wynik |
|---|---|---|---|---|
| 1 — po napisaniu testów | 415 | 307 | 108 | **74,0%** ❌ (< 80%) |
| 2 — po analizie i uzupełnieniu testów | 415 | 361 | 54 | **87,0%** ✅ |

**Analiza 108 mutantów z 1. przebiegu** ([`mutmut_przebieg1.txt`](raporty/mutmut_przebieg1.txt)):
* **Błąd konfiguracji narzędzia** — mutmut 2.5 uznaje mutanta za zabitego tylko przy kodzie wyjścia 1.
  Mutant psujący import modułu (np. `Decimal("XX0.01XX")`) kończy pytest kodem 2, więc był liczony jako
  „przeżył”. Naprawione skryptem [`scripts/mutmut_runner.sh`](scripts/mutmut_runner.sh).
* **Rzeczywiste luki w testach (dopisano 19 testów):**
  * `and` → `or` w warunku „czytelnik ma odłożony egzemplarz tego tytułu” — brak przypadku z odłożonym egzemplarzem *innego* tytułu;
  * zamiana wag 1↔3 w cyfrze kontrolnej ISBN-13 — jedyny przykład testowy (978-0-306-40615-7) **przypadkiem daje tę samą cyfrę kontrolną** dla obu wag; dodano dwa inne numery;
  * wartości brzegowe konfiguracji polityki (1 dzień, limit 1, kara 0 zł) i brak klucza `max_loans`;
  * niezmienność polityki (`frozen=True`), wartości domyślne modeli, etykiety stanów;
  * rezerwacja w stanie innym niż „gotowa” z ustawionym egzemplarzem;
  * pełne wyjście demonstracji i uruchomienie `python -m library_lending`.

**Pozostałe 54 mutanty z 2. przebiegu** ([`mutmut.txt`](raporty/mutmut.txt)):
* **48 — zmiana treści komunikatu** (np. `"Kwota…"` → `"XXKwota…XX"`). Testy sprawdzają kluczową frazę komunikatu
  wyrażeniem regularnym, a nie cały tekst — to świadoma decyzja (testy nie psują się przy zmianie redakcji komunikatu).
* **5 — mutanty równoważne** (nie zmieniają działania programu): 2× `TypeVar`, `rsplit("-", 2)` dla identyfikatorów
  z jednym myślnikiem, `text != "XXXX"` w miejscu, do którego pusty tekst nigdy nie dociera, nazwisko autora w demo.
* **1 — separator listy przetrzymanych egzemplarzy** (`", "`) — testy mają tylko jeden przetrzymany egzemplarz.
  Kandydat do uzupełnienia.
* **1 — przekroczenie czasu** (`if held is None` w anulowaniu rezerwacji) — liczony jako wykryty.

### 6.4 Problemy wykryte w trakcie realizacji
| # | Problem | Jak wykryty | Rozwiązanie |
|---|---|---|---|
| P-1 | Czytelnik z odłożonym egzemplarzem mógł wypożyczyć *inny* egzemplarz tego samego tytułu — rezerwacja „wisiała” i blokowała egzemplarz dla innych; można było też mieć 2 egzemplarze jednego tytułu. | Przegląd logiki przy pisaniu tablicy decyzyjnej (materializacja ryzyka RZ-04) | Doprecyzowano RB-01 i RB-07, dodano testy `test_second_copy_of_same_title_is_refused`, `test_reader_with_hold_must_take_the_held_copy` |
| P-2 | Pokrycie gałęzi 99,5% — niesprawdzona gałąź: czytelnik z rezerwacją innego tytułu wypożycza dostępny egzemplarz. | `pytest-cov` (gałąź 181→180 w `service.py`) | Dodano `test_reservation_of_other_title_does_not_prevent_borrowing` → 100% |
| P-3 | Wynik testów mutacyjnych 74% < 80% (KA-07 niespełnione). | `mutmut` | Analiza mutantów i 19 nowych testów → 87,0% (sekcja 6.3) |
| P-4 | Narzędzie liczyło mutanty psujące import jako „przeżyłe”. | Ręczna weryfikacja podejrzanego wyniku | Skrypt runnera normalizujący kod wyjścia |
| P-5 | mutmut 3.x na macOS: wszystkie 675 mutantów kończyły się błędem `segfault` (`setproctitle` po `fork()`). | Pierwsze uruchomienie | Ręczne sprawdzenie, że błąd jest po stronie narzędzia; użyto mutmut 2.5.1 |
| P-6 | pylint 9,85/10 — ostrzeżenia projektowe dla klas danych i protokołów; flake8: 1 za długa linia. | `pylint`, `flake8` | Złagodzone 3 progi z uzasadnieniem w `pyproject.toml`; poprawiona linia → 10,00/10, 0 uwag |

Wniosek z P-4 i P-5: **wyniki narzędzi też trzeba weryfikować**. Gdyby nie ręczne sprawdzenie, raport
pokazywałby błędną (zaniżoną) skuteczność testów.

---

## 7. Wnioski
**Czy rozwiązanie spełnia wymagania jakościowe?** Tak — wszystkie 12 kryteriów akceptacji (KA-01…KA-12)
jest spełnionych, w tym te z wyraźnym zapasem (wydajność > 100× poniżej limitu, pokrycie 100%).
Najwięcej wniosło połączenie trzech technik: testów brzegowych (dokładność kar), testu stanowego
z niezmiennikami (spójność stanu) i testów mutacyjnych, które pokazały, że **100% pokrycia nie oznacza
skutecznych testów** — przy pełnym pokryciu początkowo przeżywało 26% mutantów (tylko kilka z powodu
błędu konfiguracji narzędzia, pozostałe — z powodu luk w testach).

**Najbardziej ryzykowne obszary:**
1. **Kolejka rezerwacji i stany egzemplarzy** (RZ-02, RZ-03) — najwięcej logiki i przejść stanów; tu znaleziono
   lukę P-1. Ryzyko obniżone testem stanowym, ale pozostaje największe przy dalszym rozwoju.
2. **Naliczanie kar** (RZ-01) — dotyczy pieniędzy; ryzyko obniżone (`Decimal`, wartości brzegowe, własności).
3. **Obszary poza prototypem** — współbieżność (RZ-11) oraz dane osobowe i dostęp (RZ-05) są tylko
   zaakceptowane, nie rozwiązane. Przed wdrożeniem to one byłyby ryzykami o najwyższym priorytecie.

**Co można byłoby poprawić:**
* trwałe przechowywanie danych w bazie (np. SQLite/PostgreSQL) z transakcjami — rozwiązuje RZ-11 i zastępuje ręczną atomowość;
* kontrola dostępu (role bibliotekarz/administrator), dziennik audytu operacji, szyfrowanie danych osobowych (RZ-05);
* kolejka powiadomień z ponawianiem wysyłki zamiast samego logowania błędu (RZ-10);
* uwzględnienie dni zamknięcia biblioteki (święta) przy liczeniu kar i terminów;
* testy mutacyjne w CI (np. raz w tygodniu) i dodatkowy test separatora listy przetrzymanych egzemplarzy;
* REST API lub interfejs graficzny z testami end-to-end i testami użyteczności z bibliotekarzami.

---

## 8. Uzasadnienie kluczowych decyzji
* **`Decimal` zamiast `float`.** `0.1 + 0.2 != 0.3` w `float`. Przy pieniądzach to niedopuszczalne (RZ-01), dlatego `float` jest jawnie odrzucany przy wpłatach.
* **Wstrzykiwany zegar (`Clock`).** Reguły zależą od dat, więc testy muszą móc „przesunąć czas” w sposób deterministyczny. Bez tego testy terminów byłyby niestabilne albo niemożliwe.
* **„Najpierw walidacja, potem zmiana” (RB-10).** Proste i sprawdzalne podejście do atomowości bez transakcji. Hypothesis sprawdza je automatycznie dla każdej odrzuconej operacji.
* **Test stanowy z niezmiennikami.** Ręcznie pisane przypadki sprawdzają scenariusze, które przewidziałam. Losowe sekwencje operacji sprawdzają też kombinacje, o których nie pomyślałam, a to w kolejce rezerwacji jest największe ryzyko (RZ-02, RZ-03).
* **Próg pokrycia 90% / 85%.** Wysoki, ale osiągalny; 100% nie jest celem samym w sobie. Dlatego dodatkowo mierzę skuteczność testów testami mutacyjnymi (RZ-09).
* **Złagodzenie trzech reguł pylinta** (`max-attributes`, `min-public-methods`, `max-public-methods`). Klasy danych mają naturalnie wiele pól, a protokoły (`Clock`, `Notifier`) jedną metodę. Zmiana jest jawna w `pyproject.toml` i opisana komentarzem.
* **Powiadomienia nie przerywają operacji.** Zwrot książki jest ważniejszy niż e-mail. Utrata powiadomienia jest mniej szkodliwa niż wycofanie zwrotu (RZ-10).

---

## 9. Jak uruchomić
```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m library_lending          # demonstracja scenariusza
pytest                             # wszystkie testy
pytest -m acceptance               # tylko scenariusze akceptacyjne (także: unit, integration, property, performance)
pytest --cov                       # testy + pokrycie
./scripts/generuj_raporty.sh       # wszystkie raporty do katalogu raporty/

pip install -e ".[mutacje]"        # testy mutacyjne (ok. 15 min)
./scripts/generuj_raporty.sh --mutmut
```

Struktura repozytorium:
```
src/library_lending/    kod systemu
tests/                  testy (pytest + Hypothesis)
raporty/                wyniki narzędzi jakości
scripts/                skrypt generujący raporty
.github/workflows/      CI (GitHub Actions)
```
