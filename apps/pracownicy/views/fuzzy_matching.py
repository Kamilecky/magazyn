# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 5 z 9: różne nazwy tej samej pracy
# ------------------------------------------------------------------------------
# Problem: plan i macierz kompetencji to osobne pliki, więc tę samą pracę opisują
# różnymi nazwami. Człowiek to zauważy, program potrzebuje reguł.
# Co robi: próbuje dopasować nazwę od metody najpewniejszej do najmniej pewnej:
#     identyczna nazwa -> część nazwy -> wspólne słowa -> ręczna lista wyjątków
# Po co: dzięki temu wiemy, które oceny pracownika pasują do czynności z planu.
# Gdy nowa nazwa z planu nie zostanie rozpoznana, dopisuje się ją do _MANUAL_MAP.
# ==============================================================================

"""Fuzzy-matching nazw aktywności planu do grup procesowych (macierz kompetencji).

Wydzielone z dawnego views.py — używane zarówno przez macierz.py jak i przydzial.py,
więc musi żyć w module bez zależności od Django views/models poza grupy_procesowe.
"""
import re

from ..grupy_procesowe import GRUPY_PROCESOWE as _GP

# Kompilowane raz przy imporcie modułu, nie przy każdym wywołaniu
_ws_re = re.compile(r'\s+')                # dopasowuje wielokrotne spacje
_paren_sp_re = re.compile(r'\s+([)\]])')   # dopasowuje spację przed ) lub ]
_punct_re = re.compile(r'[^a-ząćęłńóśźż0-9\s]')  # dopasowuje znaki interpunkcyjne


# Normalizuje string: małe litery, pojedyncze spacje, usuwa spację przed nawiasami
def _nrm(s: str) -> str:
    return _paren_sp_re.sub(r'\1', _ws_re.sub(' ', s.strip().lower()))


# Wyciąga zbiór słów (min 3 znaki) po normalizacji i usunięciu interpunkcji
# Używane do porównania zbiorów słów zamiast dopasowania podciągu
def _words(s: str) -> set:
    return set(w for w in _punct_re.sub(' ', _nrm(s)).split() if len(w) >= 3)


# Słownik: numer_grupy → obiekt grupy procesowej (szybkie wyszukiwanie po numerze)
_GP_BY_NR: dict[int, dict] = {g['nr']: g for g in _GP}

# Słownik: nazwa_czynności → grupa procesowa (dla dokładnego dopasowania nazwy)
_akt_to_group_exact: dict[str, dict] = {c: g for g in _GP for c in g['czynnosci']}

# Ręczne mapowanie dla aktywności których fuzzy-matching nie obejmuje automatycznie
# Klucz: znormalizowana nazwa aktywności z planu, wartość: lista numerów grup procesowych
_MANUAL_MAP: dict[str, list[int]] = {
    _nrm('Konsolidacje + zasileniacC(P3/P4/P7)/R1/R2'): [11, 49],
    _nrm('Retail OUT'): [54],
    _nrm('Zwroty Retail IN'): [7, 21, 27],
    _nrm('Zwroty Retail OUT'): [22, 54],
    _nrm('Total Batch'): [9, 38, 39, 40],
    _nrm('ECOM PACK'): [52],
    _nrm('Prasa Hurty'): [24],
    _nrm('Prasa KDR'): [24, 56],
    _nrm('Prasa Przyjęcia'): [24],
    _nrm('Prasa Uzupełnienia'): [24, 56],
    _nrm('Prasa VAS'): [24, 41],
}


# Przykład: nazwy „Total Batch” nie ma w macierzy, więc lista wyjątków powyżej
# wskazuje dla niej grupy 9, 38, 39 i 40.
def _find_all_groups(akt_nazwa: str) -> list[dict]:
    """Fuzzy-match nazwy aktywności planu do grup procesowych z macierzy.

    Kolejność dopasowania (fallback chain):
    1. Dokładne dopasowanie nazwy czynności
    2. Podciąg nazwy grupy (min 3 znaki) lub podzbiór słów grupy (min 2 słowa)
    3. Podciąg nazwy czynności (min 4 znaki) lub podzbiór słów czynności
    4. Ręczna mapa _MANUAL_MAP dla znanych wyjątków
    """
    norm = _nrm(akt_nazwa)
    result: list[dict] = []
    seen_nrs: set[int] = set()

    # Krok 1: dokładne dopasowanie nazwy czynności
    exact = _akt_to_group_exact.get(akt_nazwa)
    if exact:
        return [exact]
    if len(norm) < 2:
        return result

    norm_words = _words(akt_nazwa)
    for g in _GP:
        if g['nr'] in seen_nrs:
            continue
        g_norm = _nrm(g['nazwa'])
        g_words = _words(g['nazwa'])
        # Krok 2a: podciąg nazwy grupy (np. "Batch" w "Batch Mezz P3/P4/P7")
        if len(norm) >= 3 and (norm in g_norm or g_norm in norm):
            result.append(g); seen_nrs.add(g['nr']); continue
        # Krok 2b: podzbiór słów (np. {"Sort", "PTS"} ⊆ {"Sort", "PTS", "PTL"})
        if (len(norm_words) >= 2 and len(g_words) >= 2
                and (norm_words.issubset(g_words) or g_words.issubset(norm_words))):
            result.append(g); seen_nrs.add(g['nr']); continue
        # Krok 3: sprawdź poszczególne czynności w grupie
        for c in g['czynnosci']:
            c_norm = _nrm(c)
            c_words = _words(c)
            if (len(norm) >= 4 and norm in c_norm) or (len(c_norm) >= 4 and c_norm in norm):
                result.append(g); seen_nrs.add(g['nr']); break
            if (len(norm_words) >= 2 and len(c_words) >= 2
                    and (norm_words.issubset(c_words) or c_words.issubset(norm_words))):
                result.append(g); seen_nrs.add(g['nr']); break
    # Krok 4: ręczna mapa dla przypadków których algorytm nie obsługuje
    if not result:
        for nr in _MANUAL_MAP.get(norm, []):
            mg = _GP_BY_NR.get(nr)
            if mg:
                result.append(mg)
    return result
