#!/usr/bin/env bash
# Uruchamia wszystkie narzędzia jakości i zapisuje ich wyniki w katalogu raporty/.
# Użycie (w aktywnym środowisku wirtualnym): ./scripts/generuj_raporty.sh [--mutmut]
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p raporty

run() {  # run <plik> <polecenie...>
    local out="raporty/$1"; shift
    echo "\$ $*" > "$out"
    "$@" >> "$out" 2>&1
    echo "[kod wyjścia: $?]" >> "$out"
    anonymize "$out"
    echo "zapisano $out"
}

anonymize() {  # usuwa lokalne ścieżki i nazwę komputera (raporty są publiczne)
    perl -pi -e 'BEGIN { $p = quotemeta(shift); $q = quotemeta(shift) } s/$p/./g; s/$q/../g; s/hostname="[^"]*"/hostname="localhost"/g' \
        "$PWD" "$(dirname "$PWD")" "$@"
}

run pytest.txt        python -m pytest -v -p no:cacheprovider --junitxml=raporty/junit.xml
run pokrycie.txt      python -m pytest -q -p no:cacheprovider --cov --cov-report=term-missing
run flake8.txt        flake8 src tests
run pylint.txt        pylint src/library_lending
run mypy.txt          mypy
run radon_cc.txt      radon cc src -s -a
run radon_mi.txt      radon mi src -s
run xenon.txt         xenon --max-absolute B --max-modules A --max-average A src
run bandit.txt        bandit -r src
run wydajnosc.txt     python -m pytest -q -s -p no:cacheprovider -m performance
anonymize raporty/junit.xml

if [[ "${1:-}" == "--mutmut" ]]; then
    # wymaga: pip install -e ".[mutacje]"  (mutmut 2.5.1, konfiguracja w pyproject.toml)
    rm -f .mutmut-cache
    PYTHON="${PYTHON:-python}" mutmut run --no-progress > /dev/null 2>&1
    run mutmut.txt mutmut results
    python - >> raporty/mutmut.txt <<'PY'
import sqlite3
rows = dict(sqlite3.connect(".mutmut-cache").execute(
    "select status, count(*) from Mutant group by status").fetchall())
total = sum(rows.values())
detected = rows.get("ok_killed", 0) + rows.get("ok_suspicious", 0) + rows.get("bad_timeout", 0)
print("\nPodsumowanie:", rows)
print(f"Wykryte mutanty: {detected}/{total} = {100 * detected / total:.1f}%")
PY
fi
