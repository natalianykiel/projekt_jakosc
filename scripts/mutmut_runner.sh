#!/usr/bin/env bash
# Runner testów dla mutmut 2.5.
# mutmut 2.5 uznaje mutanta za zabitego tylko przy kodzie wyjścia 1. Gdy mutant psuje import
# modułu, pytest kończy się kodem 2 (błąd kolekcji) — bez tej normalizacji taki mutant
# zostałby błędnie policzony jako „przeżył”.
HYPOTHESIS_PROFILE=mutacje "${PYTHON:-python}" -m pytest -x -q -p no:cacheprovider -m "not performance" || exit 1
