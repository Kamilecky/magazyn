# ==============================================================================
# DLA MANAGERA | Spis widoków głównego modułu
# ------------------------------------------------------------------------------
# Co robi: zbiera widoki z kilku plików, żeby reszta programu znajdowała je w jednym
# miejscu. Lista poniżej to dobry spis treści tego katalogu.
# ==============================================================================

"""Widoki apps.pracownicy, rozbite wg odpowiedzialności (dawniej jeden plik views.py 2049 linii):

- crud.py         — listy/usuwanie pracowników i planów dziennych
- macierz.py       — macierz procesowa
- przydzial.py     — orkiestracja algorytmu przydziału (przydzial_flow.py) + widoki wyników
- import_plan.py   — import planu zmianowego
- import_etat.py   — import pracowników etatowych (kompetencje + struktura)
- import_apt.py    — import pracowników APT (agencyjnych)
- fuzzy_matching.py — dopasowanie nazw aktywności do grup procesowych (współdzielone)
- utils.py         — drobne pomocnicze funkcje (katalog tmp, paginacja)

Re-eksportuje wszystkie widoki i `_wykonaj_przydzial`, żeby `apps.pracownicy.urls`,
`apps.pracownicy.urls_import` (wzorzec `from . import views; views.nazwa_widoku`)
i `apps.pracownicy.tests` (`from .views import _wykonaj_przydzial`) działały bez zmian.
"""
# Listy, szczegóły i usuwanie
from .crud import (
    kompetencje_pracownika,
    lista,
    lista_pracownikow_apt,
    plany_lista,
    usun_plan,
    usun_pracownika,
    usun_wszystkich,
)
# Trzy importy z Excela
from .import_apt import import_pracownicy_apt
from .import_etat import import_pracownicy
from .import_plan import import_plan_zmianowy
# Ranking osób w grupach prac
from .macierz import macierz_procesowa
# Algorytm przydziału, strona wyników i plik Excel
from .przydzial import (
    _wykonaj_przydzial,
    eksport_przydzialu_xlsx,
    przydziel_plan,
    wyniki_przydzialu,
)

# Oficjalna lista tego, co ten pakiet udostępnia reszcie aplikacji
__all__ = [
    'kompetencje_pracownika',
    'lista',
    'lista_pracownikow_apt',
    'plany_lista',
    'usun_plan',
    'usun_pracownika',
    'usun_wszystkich',
    'import_pracownicy_apt',
    'import_pracownicy',
    'import_plan_zmianowy',
    'macierz_procesowa',
    'przydziel_plan',
    'wyniki_przydzialu',
    'eksport_przydzialu_xlsx',
    '_wykonaj_przydzial',
]
