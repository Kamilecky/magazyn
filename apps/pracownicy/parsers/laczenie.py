# ==============================================================================
# DLA MANAGERA | Rozpoznawanie tej samej osoby w kilku plikach i arkuszach
# ------------------------------------------------------------------------------
# Co robi: łączy informacje o jednej osobie, a dwie różne osoby o tym samym imieniu
# i nazwisku zostawia osobno.
# Jak rozpoznaje: najpierw numer ewidencyjny, potem data zatrudnienia, a na końcu
# zmiana, dział i stanowisko. Gdy to nie wystarcza, decyduje kolejność w pliku,
# dlatego każde powtórzone nazwisko trafia do ostrzeżeń w podglądzie.
# ==============================================================================

"""Łączenie rekordów osób z wielu źródeł (arkusze, pliki) bez gubienia imienników."""
from collections import Counter, defaultdict


# Osoba do porównań: nazwisko i imię. To za mało, żeby odróżnić imienników
def klucz_osoby(osoba: dict) -> tuple[str, str]:
    return osoba['nazwisko'], osoba['imie']


# Ujednolica numer ewidencyjny: "00111", "111" i "111.0" to ten sam numer.
# Wpisy bez cyfr ("-", "#N/A") oznaczają brak numeru
def norm_nr(nr) -> str:
    s = str(nr or '').strip().upper().removesuffix('.0').lstrip('0')
    return s if any(z.isdigit() for z in s) else ''


# Ocenia, jak bardzo dwa wpisy wyglądają na tę samą osobę (większe = lepiej).
# None oznacza różne osoby: mają różne numery ewidencyjne albo (w obrębie jednego pliku)
# różne daty zatrudnienia
def _zgodnosc(a: dict, b: dict, rozne_daty_to_rozne_osoby: bool) -> tuple | None:
    daty = {o.get('data_zatrudnienia') for o in (a, b)} - {None, ''}
    if rozne_daty_to_rozne_osoby and len(daty) == 2:
        return None
    nr_a, nr_b = norm_nr(a.get('nr_ewidencyjny')), norm_nr(b.get('nr_ewidencyjny'))
    if nr_a and nr_b and nr_a != nr_b:
        return None

    # Czy oba wpisy mają w tym polu tę samą, niepustą wartość
    def rowne(pole):
        x, y = (str(o.get(pole) or '').strip().upper() for o in (a, b))
        return bool(x) and x == y

    # Kolejność ma znaczenie: numer przebija datę, a data przebija pozostałe pola
    return (
        bool(nr_a) and nr_a == nr_b,
        rowne('data_zatrudnienia'),
        sum(map(rowne, ('zmiana', 'zmiana_grupa', 'dzial', 'stanowisko', 'departament'))),
    )


def polacz_osoby(baza: list[dict], nowe: list[dict], scal, *, ten_sam_plik: bool = False) -> list[dict]:
    """
    Dołącza `nowe` do `baza`. Każdy wpis łączy się najwyżej z jednym wpisem z drugiej listy;
    wpisy bez pary zostają osobnymi osobami. `scal(a, b)` buduje wspólny rekord.
    `ten_sam_plik`: łączymy arkusze jednego pliku, więc inna data zatrudnienia to inna osoba.
    Między plikami data może się różnić przez literówkę, dlatego tam tylko pomaga w wyborze.
    """
    # Pogrupuj wpisy z obu list po nazwisku i imieniu
    indeksy_bazy, indeksy_nowych = defaultdict(list), defaultdict(list)
    for i, osoba in enumerate(baza):
        indeksy_bazy[klucz_osoby(osoba)].append(i)
    for j, osoba in enumerate(nowe):
        indeksy_nowych[klucz_osoby(osoba)].append(j)

    wynik = list(baza)
    polaczone = set()
    for klucz, js in indeksy_nowych.items():
        # Wszystkie możliwe pary imienników, od najbardziej do najmniej zgodnej
        pary = [
            (ocena, i, j)
            for i in indeksy_bazy.get(klucz, ()) for j in js
            if (ocena := _zgodnosc(baza[i], nowe[j], ten_sam_plik)) is not None
        ]
        # Najpewniejsze pary łączymy najpierw, żeby nikt nie zabrał cudzego wpisu
        pary.sort(key=lambda para: para[0], reverse=True)
        zajete = set()
        for _, i, j in pary:
            if i not in zajete and j not in polaczone:
                wynik[i] = scal(baza[i], nowe[j])
                zajete.add(i)
                polaczone.add(j)
    # Na koniec dopisz osoby, których nie było w pierwszej liście
    return wynik + [osoba for j, osoba in enumerate(nowe) if j not in polaczone]


# Ostrzeżenia dla użytkownika o osobach, których nie da się odróżnić po samym nazwisku
def ostrzezenia_o_imiennikach(osoby: list[dict]) -> list[str]:
    return [
        f'{nazwisko} {imie}: ta osoba występuje {ile} razy i zostanie zapisana jako {ile} różne osoby. '
        f'Sprawdź, czy to nie powtórzony wiersz i czy dane są przypisane właściwie.'
        for (nazwisko, imie), ile in Counter(map(klucz_osoby, osoby)).items() if ile > 1
    ]
