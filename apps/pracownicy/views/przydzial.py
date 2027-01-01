# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 7 z 9: przydział krok po kroku
# ------------------------------------------------------------------------------
# Co robi: to centrum aplikacji. Zbiera dane, uruchamia algorytm i pokazuje wynik.
# Zasady wyboru osób są w przydzial_flow.py. Tutaj jest kolejność działań.
#
# Co się dzieje po kliknięciu „Przypisz pracowników” (szukaj w kodzie słowa KROK):
#     KROK 1  ilu ludzi potrzeba przy każdej czynności
#     KROK 2  kto jest dostępny (bez nieobecnych)
#     KROK 3  jak dobrze każdy zna daną pracę
#     KROK 4  oceny pracowników agencyjnych
#     KROK 5  porównanie nazw działów
#     KROK 6  przydział dla zmian I, II i III
#     KROK 7  przydział dla zmiany D (Prasa/KDR)
#     KROK 8  uzupełnienie wolnych miejsc
#     KROK 9  lista osób bez miejsca i ostrzeżenia
#
# Jak pokazać ten długi plik managerowi: wystarczy przejść po nagłówkach KROK,
# a szczegóły między nimi zostawić programistom.
# ==============================================================================

"""Silnik orkiestracji przydziału (wrapper wokół przydzial_flow.py) + widoki wyników.

`_wykonaj_przydzial` jest thin orchestratorem wokół prawdziwego silnika NetworkX
min-cost flow w `apps/pracownicy/przydzial_flow.py` — patrz tam i w CLAUDE.md po
pełny opis modelu kosztów (hierarchia P1/P2/P3, etat-przed-APT, itd.).
"""
import math
import re

from django.contrib import messages
from django.db.models import Avg
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.konta.decorators import hr_lub_kierownik
from .. import przydzial_flow
from ..eksport_excel import buduj_skoroszyt
from ..grupy_procesowe import GRUPY_PROCESOWE as _GP
from ..models import (
    AbsencjaPracownika,
    Aktywnosc,
    KolumnaAPT,
    KompetencjaPracownika,
    KonfiguracjaZmian,
    PlanDzienny,
    Pracownik,
    PracownikAPT,
    PrzydzialDzienny,
    ZapotrzebowanieGodzinowe,
)
from .fuzzy_matching import _find_all_groups

# ── Przydział pracowników do planu ────────────────────────────────────────────

# Sektory priorytetowe — ich pracownicy są force-assignowani jeśli nie zostali przydzieleni
_PRIORITY_DEPTS = frozenset({'IN', 'OB', 'FF', 'ZW', 'PR'})

# Słowa kluczowe do dopasowania kodu departamentu na nazwę działu z planu (case-insensitive)
_DEPT_KEYWORDS: dict[str, list[str]] = {
    'IN': ['in', 'ib', 'inbound', 'przej', 'odbi'],
    'OB': ['ob', 'outbound', 'ekspedy', 'wysy'],
    'FF': ['ff', 'fulfil', 'kompl'],
    'ZW': ['zw', 'zwrot', 'return'],
    'PR': ['pr', 'prasa', 'press'],
}


# Normalizacja string do porównań: małe litery, usunięcie spacji brzegowych
def _norm(s: str) -> str:
    return s.strip().lower() if s else ''


# Sprawdza czy dział pracownika pasuje do działu aktywności (dopasowanie podciągu w obu kierunkach)
def _dzialy_match(dzial_p: str, dzial_a: str) -> bool:
    a, b = _norm(dzial_p), _norm(dzial_a)
    return bool(a and b and (a in b or b in a))


# Ujednolica kod departamentu z Excela: "OB.", " ob" i "OB" to ten sam kod
def _kod_departamentu(departament: str) -> str:
    return (departament or '').strip().rstrip('. ').upper()


# Czy system zna ten kod. Pusty kod i agencje (APT 1-4) są poprawne, choć nie mają działu w planie
def _znany_departament(departament: str) -> bool:
    kod = _kod_departamentu(departament)
    return not kod or kod.startswith('APT') or kod in _DEPT_KEYWORDS


# Sprawdza czy kod departamentu (IN/OB/FF/ZW/PR) odpowiada nazwie działu z planu
def _dept_matches_akt(departament: str, dzial_a: str) -> bool:
    """Dopasuj kod departamentu (IN/OB/FF/ZW/PR) do nazwy działu z planu."""
    keywords = _DEPT_KEYWORDS.get(_kod_departamentu(departament), [])
    z = _norm(dzial_a)
    return bool(z and any(kw in z or z.startswith(kw) for kw in keywords))


# Zwraca kod strefy dla nazwy działu z planu, lub '' jeśli brak dopasowania
def _dept_for_dzial(dzial: str) -> str:
    """Zwróć kod strefy (IN/OB/FF/ZW/PR) dla nazwy działu z planu, lub '' jeśli brak."""
    z = _norm(dzial)
    for dept, keywords in _DEPT_KEYWORDS.items():
        if any(kw in z or z.startswith(kw) for kw in keywords):
            return dept
    return ''


# Wyciąga skrót sektora z nazwy arkusza (np. "Struktura FF" → "FF")
def _sektor(arkusz: str) -> str:
    """Wyciągnij skrót sektora z nazwy arkusza, np. 'Struktura FF' → 'FF'."""
    s = arkusz.strip()
    pfx = 'struktura '
    if s.lower().startswith(pfx):
        return s[len(pfx):].strip()
    return ''


# Sprawdza czy pracownik pasuje do aktywności przez dowolne z trzech kryteriów:
# stanowisko == nazwa aktywności, dział pracownika ⊂ dział aktywności, kod departamentu pasuje
def _pasuje_do_aktywnosci(p, akt_nazwa_norm: str, akt_dzial: str) -> bool:
    """True jeśli pracownik pasuje do aktywności przez dowolne kryterium."""
    return (
        _norm(p.stanowisko) == akt_nazwa_norm
        or _dzialy_match(p.dzial, akt_dzial)
        or _dept_matches_akt(p.departament, akt_dzial)
    )


def _wykonaj_przydzial(plan: PlanDzienny) -> dict:
    """
    Algorytm przydziału pracowników do aktywności planu dziennego — NetworkX min-cost flow.

    Dla każdej (aktywność, zmiana) z planu: capacity = ceil(max godzinowego zapotrzebowania).

    Hierarchia priorytetów jest leksykograficzna, nie ważona (patrz przydzial_flow.py):
      P1 — zgodność zmiany (A/B/C/D): twardy filtr — pracownik niezgodny ze zmianą
           w ogóle nie wchodzi do grafu przepływu tego "bucketu".
      P2 — zgodność działu (fuzzy, difflib + kod departamentu): PENALTY_DZIAL dominuje
           nad całym zakresem kosztu P3, więc żadna kompetencja nie przebije złego działu.
      P3 — ocena kompetencji: różnicuje wyłącznie kandydatów już zgodnych w P1 i P2.

    `networkx.max_flow_min_cost` maksymalizuje liczbę przydzieleń PRZED minimalizacją
    kosztu — dzięki temu priorytetowi (IN/OB/FF/ZW/PR) bez dopasowania działu wciąż
    mogą zostać przydzieleni (z karą PENALTY_DZIAL), jeśli to jedyny sposób wypełnienia
    wolnego miejsca, bez osobnego "force-assign".

    Etatowi i APT rozwiązywani są w dwóch kolejnych przepływach na bucket: etat najpierw,
    APT wypełnia wyłącznie pozostałą pojemność — APT nigdy nie wypiera etatowego
    pracownika, nawet przy wyższej kompetencji (decyzja świadoma, nie ograniczenie modelu).

    Nieprzydzieleni → sekcja __fillers__ (bez przypisanej aktywności).
    """
    # ═══ KROK 1: ilu ludzi potrzeba ═══
    # Plan podaje liczbę osób na każdą godzinę. Bierzemy najwyższą wartość ze zmiany
    # i zaokrąglamy w górę, np. szczyt 3,2 osoby oznacza 4 miejsca.
    # Wczytaj zapotrzebowanie godzinowe: (akt_pk, zmiana) → {godzina: liczba_osob}
    zap_qs = (ZapotrzebowanieGodzinowe.objects
              .filter(plan=plan)
              .select_related('aktywnosc'))

    plan_godziny: dict[tuple, dict[int, float]] = {}
    for zap in zap_qs:
        key = (zap.aktywnosc_id, zap.zmiana)
        plan_godziny.setdefault(key, {})[zap.godzina] = zap.liczba_osob

    if not plan_godziny:
        return {}

    akt_pks_in_plan = {k[0] for k in plan_godziny}
    # Cache aktywności — unikamy wielokrotnych zapytań do DB podczas iteracji
    akt_cache = {a.pk: a for a in Aktywnosc.objects.filter(pk__in=akt_pks_in_plan)}

    # ═══ KROK 2: kto jest dostępny ═══
    # Nieobecnych pomijamy, ale tylko wtedy, gdy plan ma wpisaną datę. Bez daty program
    # nie wie, który dzień sprawdzić, i traktuje wszystkich jako obecnych.
    # Pracownicy etatowi — wyklucz APT (departament zaczynający się od "APT")
    pracownicy = [
        p for p in Pracownik.objects.all()
        if not p.departament.strip().upper().startswith('APT')
    ]
    pk_to_p = {p.pk: p for p in pracownicy}

    # Zbiór PKi pracowników nieobecnych w dniu planu (blokuje ich od przydziału)
    nieobecni_pks: set[int] = set()
    if plan.data_planu:
        nieobecni_pks = set(
            AbsencjaPracownika.objects
            .filter(data=plan.data_planu)
            .values_list('pracownik_id', flat=True)
        )

    # Mapa kompetencji: pracownik_pk → zbiór pk aktywności z wynikiem > 0
    komp_map: dict[int, set[int]] = {}
    for k in KompetencjaPracownika.objects.filter(aktywnosc_id__in=akt_pks_in_plan, wynik__gt=0):
        komp_map.setdefault(k.pracownik_id, set()).add(k.aktywnosc_id)

    # ═══ KROK 3: jak dobrze każdy zna daną pracę ═══
    # Ocena to średnia z podobnych czynności (z tej samej grupy prac), w skali 0-50.
    # --- Oblicz oceny pracowników przez macierz procesową ---
    # Dla każdej aktywności z planu: fuzzy-match do grup procesowych
    # worker_group_score[(worker_pk, plan_akt_pk)] = średnia ocena pracownika przez grupę
    _nazwa_to_pk = {a.nazwa: a.pk for a in Aktywnosc.objects.only('pk', 'nazwa')}
    akt_grupa_pks: dict[int, set[int]] = {}
    for akt_pk in akt_pks_in_plan:
        akt = akt_cache[akt_pk]
        groups = _find_all_groups(akt.nazwa)
        # Zbierz PKi wszystkich czynności z dopasowanych grup procesowych
        group_czynnosci = [c for g in groups for c in g['czynnosci']]
        akt_grupa_pks[akt_pk] = {_nazwa_to_pk[n] for n in group_czynnosci if n in _nazwa_to_pk}

    all_group_pks = set()
    for pks in akt_grupa_pks.values():
        all_group_pks.update(pks)

    worker_group_score: dict[tuple, float] = {}
    if all_group_pks:
        rows = (KompetencjaPracownika.objects
                .filter(aktywnosc_id__in=all_group_pks, wynik__gt=0)
                .values('pracownik_id', 'aktywnosc_id')
                .annotate(avg=Avg('wynik')))
        # Odwrotny indeks: aktywnosc_pk → zbiór plan_akt_pks które ją zawierają
        group_pk_to_plan_akt: dict[int, set[int]] = {}
        for plan_akt_pk, group_pks in akt_grupa_pks.items():
            for gpk in group_pks:
                group_pk_to_plan_akt.setdefault(gpk, set()).add(plan_akt_pk)
        # Akumuluj sumy i liczby do obliczenia średniej per (worker, plan_akt)
        _sums: dict[tuple, float] = {}
        _cnts: dict[tuple, int] = {}
        for row in rows:
            wpk = row['pracownik_id']
            apk = row['aktywnosc_id']
            avg = float(row['avg'])
            for plan_akt_pk in group_pk_to_plan_akt.get(apk, set()):
                key = (wpk, plan_akt_pk)
                _sums[key] = _sums.get(key, 0.0) + avg
                _cnts[key] = _cnts.get(key, 0) + 1
        for key, s in _sums.items():
            worker_group_score[key] = s / _cnts[key]

    # ═══ KROK 4: oceny pracowników agencyjnych ═══
    # Ich plik ma tylko numery kolumn, więc najpierw sprawdzamy, jaki dział oznacza numer.
    # Pracownicy APT + mapowanie ocen na aktywności przez KolumnaAPT
    apt_pracownicy = list(PracownikAPT.objects.prefetch_related('oceny'))
    kolumna_map = {k.numer_kolumny: k.nazwa_dzialu for k in KolumnaAPT.objects.all()}
    akt_by_norm_nazwa = {_norm(a.nazwa): a for a in akt_cache.values()}

    # comp_apt[(apt_pk, akt_pk)] = najwyższa ocena APT dla tej aktywności
    comp_apt: dict[tuple, float] = {}
    for apt in apt_pracownicy:
        for ocena in apt.oceny.all():
            if ocena.ocena is None or ocena.ocena <= 0:
                continue
            nazwa_dzialu = kolumna_map.get(ocena.numer_kolumny, '')
            if not nazwa_dzialu:
                continue
            # Dopasuj nazwę działu z kolumny APT do aktywności z planu
            matched = akt_by_norm_nazwa.get(_norm(nazwa_dzialu))
            if not matched:
                for a in akt_cache.values():
                    if _dzialy_match(nazwa_dzialu, a.dzial):
                        matched = a
                        break
            if matched and matched.pk in akt_pks_in_plan:
                key = (apt.pk, matched.pk)
                comp_apt[key] = max(comp_apt.get(key, 0.0), float(ocena.ocena))
    apt_pk_to_p = {apt.pk: apt for apt in apt_pracownicy}

    # ═══ KROK 5: porównanie nazw działów ═══
    # Crosswalk fuzzy dopasowania działów (P2) — budowany raz na cały przebieg, nie per para
    pary_dzialow = {(p.dzial, a.dzial) for p in pracownicy for a in akt_cache.values()}
    crosswalk, ostrzezenia_dzialow = przydzial_flow.buduj_crosswalk_dzialow(pary_dzialow)

    # Koszt krawędzi pracownik etatowy→aktywność (P2 fuzzy/departament + P3 kompetencja)
    def _koszt_etat(w, a):
        p = pk_to_p[w['key']]
        akt = akt_cache[a['pk']]
        wynik = worker_group_score.get((p.pk, a['pk']))
        dept_kod_ok = _dept_matches_akt(p.departament, akt.dzial)
        return przydzial_flow.koszt_dopasowania(p.dzial, akt.dzial, wynik, crosswalk, dept_kod_ok=dept_kod_ok)

    # Koszt krawędzi pracownik APT→aktywność — APT nie mają pola `dzial` w danych
    # źródłowych, więc kosztuje się ich wyłącznie kompetencją (dept_kod_ok wymuszone)
    def _koszt_apt(w, a):
        apt = apt_pk_to_p[w['key']]
        wynik = comp_apt.get((apt.pk, a['pk']))
        return przydzial_flow.koszt_dopasowania('', '', wynik, crosswalk, dept_kod_ok=True)

    # Buduje wpis wyniku dla jednego przydzielonego pracownika (etat lub APT),
    # ujednolicone pola niezależnie od źródła + nowe pola audytowe P2/P3
    def _worker_dict(pk, obj, koszt, apt) -> dict:
        return {
            'pk': pk, 'imie': obj.imie, 'nazwisko': obj.nazwisko,
            'zmiana_grupa': obj.grupa if apt else obj.zmiana_grupa,
            'nieobecny': False,
            'wynik': round(koszt.kompetencja, 1) if not koszt.brak_danych else None,
            'zapychacz': False, 'apt': apt,
            # Pola audytowe (P2/P3) — pozwalają odróżnić dopasowanie idealne od awaryjnego
            'dzial_ok': koszt.dzial_ok,
            'fuzzy_score': round(koszt.fuzzy_score, 2),
            'kompetencja_uzyta': round(koszt.kompetencja, 1),
        }

    # „Bucket” to jedna zmiana. Najpierw miejsca dostają pracownicy etatowi, a agencyjni
    # wypełniają to, co zostało. To świadoma decyzja biznesowa, a nie ograniczenie techniczne.
    def _rozwiaz_bucket(eligible_etat_pks, eligible_apt_pks, shift_acts):
        """Rozwiązuje jeden bucket zmiany jako DWA kolejne przepływy min-cost:
        etat najpierw (P1/P2/P3), APT wypełnia wyłącznie pozostałą pojemność —
        APT nigdy nie wypiera etatowego pracownika (decyzja świadoma, patrz plan)."""
        activities_spec = [{'pk': akt_pk, 'capacity': cap} for akt_pk, cap, _ in shift_acts]
        # Słownik wynikowy inicjalizowany pustymi listami dla KAŻDEJ aktywności bucketu —
        # nawet tej, która ostatecznie nie dostanie nikogo (musi mieć klucz w wyniku).
        akt_assignments: dict[int, list[dict]] = {akt_pk: [] for akt_pk, _, _ in shift_acts}

        # --- Runda 1: etatowi konkurują między sobą na pełnej pojemności każdej aktywności ---
        etat_spec = [{'key': pk} for pk in eligible_etat_pks]
        etat_wynik = przydzial_flow.rozwiaz_zmiane(etat_spec, activities_spec, _koszt_etat)
        uzyci_etat: set[int] = set()
        for akt_pk in akt_assignments:
            for pk, koszt in etat_wynik.get(akt_pk, []):
                akt_assignments[akt_pk].append(_worker_dict(pk, pk_to_p[pk], koszt, apt=False))
                uzyci_etat.add(pk)

        # --- Runda 2: APT dostaje tylko to, czego etatowi nie zajęli (pojemność resztkowa) ---
        # Osobne, następujące po sobie wywołanie rozwiaz_zmiane — nie jeden wspólny graf —
        # to właśnie gwarantuje "etat zawsze przed APT": APT fizycznie nie widzi capacity,
        # które etatowi już skonsumowali, więc nie może z nimi konkurować o te same miejsca.
        residual_spec = [
            {'pk': akt_pk, 'capacity': cap - len(akt_assignments[akt_pk])}
            for akt_pk, cap, _ in shift_acts
        ]
        apt_spec = [{'key': pk} for pk in eligible_apt_pks]
        apt_wynik = przydzial_flow.rozwiaz_zmiane(apt_spec, residual_spec, _koszt_apt)
        uzyci_apt: set[int] = set()
        for akt_pk in akt_assignments:
            for pk, koszt in apt_wynik.get(akt_pk, []):
                akt_assignments[akt_pk].append(_worker_dict(pk, apt_pk_to_p[pk], koszt, apt=True))
                uzyci_apt.add(pk)

        # Sortowanie tylko kosmetyczne (wyświetlanie) — kolejność w liście nie wpływa
        # na to, KTO został przydzielony, o tym zdecydował już min-cost flow powyżej.
        for akt_pk in akt_assignments:
            akt_assignments[akt_pk].sort(key=lambda w: (-w['kompetencja_uzyta'], w['nazwisko']))

        return akt_assignments, uzyci_etat, uzyci_apt

    result: dict = {}
    globally_absent_shown: set[int] = set()  # nieobecni już umieszczeni w fillers jakiejś zmiany
    litera_map = KonfiguracjaZmian.pobierz().jako_slownik()

    # ═══ KROK 6: przydział dla zmian I, II i III ═══
    # Te same działania powtarzamy dla każdej zmiany po kolei.
    # Pętla przez 3 zmiany (I, II, III); zmiana D obsługiwana osobno po pętli
    for zmiana in (1, 2, 3):
        litera = litera_map[zmiana]

        # Aktywności tej zmiany posortowane od największego zapotrzebowania
        shift_acts: list[tuple] = []   # (akt_pk, capacity, godziny_dict)
        for akt_pk in sorted(akt_pks_in_plan):
            g = plan_godziny.get((akt_pk, zmiana))
            if not g:
                continue
            max_wymagane = max(g.values(), default=0.0)
            if max_wymagane <= 0:
                continue
            # Pojemność = sufit z maksymalnego zapotrzebowania godzinowego
            shift_acts.append((akt_pk, math.ceil(max_wymagane), g))
        shift_acts.sort(key=lambda x: -x[1])

        akt_meta: dict[int, tuple] = {akt_pk: (cap, g) for akt_pk, cap, g in shift_acts}
        shift_akt_pks = {akt_pk for akt_pk, _, _ in shift_acts}

        # P1 — twardy filtr zgodności zmiany: tylko ci wchodzą do grafu przepływu tego bucketu.
        # Rozdział priorytetowi/pozostali służy WYŁĄCZNIE klasyfikacji fillerów niżej
        # (sekcja "Fillers") — o samym przydziale i tak decyduje wspólny koszt P2/P3
        # w _rozwiaz_bucket, priorytet działowy nie daje żadnej dodatkowej przewagi w grafie.
        eligible_priority = [
            p.pk for p in pracownicy
            if przydzial_flow.pasuje_zmiana(p, litera) and _kod_departamentu(p.departament) in _PRIORITY_DEPTS
            and p.pk not in nieobecni_pks
        ]
        eligible_others = [
            p.pk for p in pracownicy
            if przydzial_flow.pasuje_zmiana(p, litera) and _kod_departamentu(p.departament) not in _PRIORITY_DEPTS
            and p.pk not in nieobecni_pks
        ]
        eligible_etat_pks = eligible_priority + eligible_others
        eligible_apt_pks = [apt.pk for apt in apt_pracownicy if przydzial_flow.apt_pasuje_zmiana(apt, litera)]

        # Tu faktycznie zapada decyzja "kto gdzie trafia" — całą resztę funkcji
        # stanowi już tylko budowanie JSON-a wyniku i klasyfikacja nieprzydzielonych.
        akt_assignments, uzyci_etat, uzyci_apt = _rozwiaz_bucket(
            eligible_etat_pks, eligible_apt_pks, shift_acts
        )

        # Kto z uprawnionych NIE dostał miejsca — trafi do sekcji fillers niżej
        unassigned_priority = {pk for pk in eligible_priority if pk not in uzyci_etat}
        unassigned_others = {pk for pk in eligible_others if pk not in uzyci_etat}
        unassigned_apt = {pk for pk in eligible_apt_pks if pk not in uzyci_apt}

        # Zbuduj wynik zmiany jako słownik: str(akt_pk) → dane aktywności
        zmiana_result: dict = {}
        for akt_pk, _, _ in sorted(shift_acts, key=lambda x: akt_cache[x[0]].nazwa):
            workers = akt_assignments.get(akt_pk, [])
            capacity, godziny = akt_meta[akt_pk]
            akt = akt_cache[akt_pk]
            zmiana_result[str(akt_pk)] = {
                'nazwa': akt.nazwa,
                'dzial': akt.dzial,
                'wymagana': capacity,
                'pracownicy': workers,
                'godziny': {str(h): v for h, v in sorted(godziny.items())},
            }

        # Dla każdej osoby bez miejsca zapisujemy powód, żeby kierownik wiedział, dlaczego:
        #     capacity       pasuje do pracy, ale wszystkie miejsca są zajęte
        #     no_match       żadna czynność na tej zmianie do niej nie pasuje
        #     no_activities  na tej zmianie nie ma zaplanowanej pracy
        #     nieobecny      ma wpisaną nieobecność
        # Fillers — pracownicy nieprzydzieleni z powodem (capacity/no_match/no_activities)
        fillers: list[dict] = []
        for pk in (*unassigned_priority, *unassigned_others):
            obj = pk_to_p[pk]
            if shift_akt_pks and any(
                _pasuje_do_aktywnosci(obj, _norm(akt_cache[apk].nazwa), akt_cache[apk].dzial)
                or apk in komp_map.get(pk, set())
                or worker_group_score.get((pk, apk), 0.0) > 0
                for apk in shift_akt_pks
            ):
                powod = 'capacity'    # pasuje ale nie ma miejsca
            elif not shift_akt_pks:
                powod = 'no_activities'
            else:
                powod = 'no_match'    # nie pasuje do żadnej aktywności
            fillers.append({'pk': pk, 'imie': obj.imie, 'nazwisko': obj.nazwisko,
                            'zmiana_grupa': obj.zmiana_grupa,
                            'nieobecny': False, 'powod': powod,
                            'sektor': _sektor(obj.arkusz),
                            'wynik': None, 'zapychacz': True, 'apt': False})
        # Nieobecni tej zmiany → fillers z flagą nieobecny=True
        for p in pracownicy:
            if p.pk not in nieobecni_pks or p.pk in globally_absent_shown:
                continue
            if przydzial_flow.pasuje_zmiana(p, litera):
                fillers.append({'pk': p.pk, 'imie': p.imie, 'nazwisko': p.nazwisko,
                                'zmiana_grupa': p.zmiana_grupa,
                                'nieobecny': True, 'powod': 'nieobecny',
                                'sektor': _sektor(p.arkusz),
                                'wynik': None, 'zapychacz': True, 'apt': False})
                globally_absent_shown.add(p.pk)
        # Nieprzydzieleni APT → fillers
        for apt_pk in unassigned_apt:
            obj = apt_pk_to_p[apt_pk]
            powod_apt = ('capacity' if any(comp_apt.get((apt_pk, apk), 0.0) > 0 for apk in shift_akt_pks)
                         else 'no_match')
            fillers.append({'pk': apt_pk, 'imie': obj.imie, 'nazwisko': obj.nazwisko,
                            'zmiana_grupa': obj.grupa,
                            'nieobecny': False, 'powod': powod_apt,
                            'wynik': None, 'zapychacz': True, 'apt': True})
        if fillers:
            # Zlicz powody fillers dla statystyk wyświetlanych w UI
            powody_cnt = {
                'nieobecny': sum(1 for f in fillers if f.get('nieobecny')),
                'capacity':  sum(1 for f in fillers if f.get('powod') == 'capacity'),
                'no_match':  sum(1 for f in fillers if f.get('powod') == 'no_match'),
            }
            zmiana_result['__fillers__'] = {
                'nazwa': '(bez przypisanej aktywności)',
                'dzial': '',
                'wymagana': len(fillers),
                'pracownicy': sorted(fillers, key=lambda w: (w['nazwisko'], w['imie'])),
                'powody': powody_cnt,
                'godziny': {},
            }

        result[str(zmiana)] = zmiana_result

    # ═══ KROK 7: przydział dla zmiany D (Prasa/KDR) ═══
    # Brygada D pracuje w innym rytmie, dlatego patrzymy na zapotrzebowanie z całego dnia.
    # Zasady wyboru osób są takie same jak wyżej.
    # ─── Zmiana D (PRASA / KDR) — osobna logika dla pracowników ze zmiana_grupy zaczynającej się od 'D' ───
    litera_d = litera_map.get(4, 'D')
    d_pracownicy = [p for p in pracownicy if przydzial_flow.pasuje_zmiana(p, litera_d)]
    d_prac_pks: set[int] = {p.pk for p in d_pracownicy}

    if d_prac_pks:
        # Grupy procesowe powiązane z Prasą/KDR
        _D_GROUPS = {24, 56}
        _D_DEPT_KW = frozenset({'kdr', 'zwrot', 'prasa'})
        # Znajdź aktywności przynależne do zmiany D na podstawie grupy procesowej lub departamentu PR
        d_akt_pks: set[int] = set()
        for akt_pk in akt_pks_in_plan:
            akt = akt_cache[akt_pk]
            groups = _find_all_groups(akt.nazwa)
            dzial_n = _norm(akt.dzial)
            in_d_dept = any(kw in dzial_n for kw in _D_DEPT_KW)
            if ((any(g['nr'] in _D_GROUPS for g in groups) and in_d_dept)
                    or _dept_matches_akt('PR', akt.dzial)):
                d_akt_pks.add(akt_pk)

        # Godziny D: agregacja max ze wszystkich zmian (D obejmuje cały dzień)
        d_act_godziny: dict[int, dict[int, float]] = {}
        # Z każdej godziny bierzemy największą potrzebę, a nie sumę zmian
        for akt_pk in d_akt_pks:
            agg: dict[int, float] = {}
            for z in (1, 2, 3):
                for h, v in plan_godziny.get((akt_pk, z), {}).items():
                    agg[h] = max(agg.get(h, 0.0), v)
            if agg:
                d_act_godziny[akt_pk] = agg

        # Liczba miejsc = największa potrzeba w ciągu dnia, zaokrąglona w górę do całych osób
        d_shift_acts: list[tuple] = []
        for akt_pk in sorted(d_akt_pks):
            g = d_act_godziny.get(akt_pk)
            if not g:
                continue
            max_wym = max(g.values(), default=0.0)
            if max_wym <= 0:
                continue
            d_shift_acts.append((akt_pk, math.ceil(max_wym), g))
        # Od czynności potrzebujących najwięcej ludzi
        d_shift_acts.sort(key=lambda x: -x[1])

        # Podręczne zestawienia: miejsca i godziny czynności oraz same numery czynności
        d_akt_meta: dict[int, tuple] = {apk: (cap, g) for apk, cap, g in d_shift_acts}
        d_shift_akt_pks = {apk for apk, _, _ in d_shift_acts}

        # Kto może pracować na zmianie D: obecni etatowi i agencyjni z grupą na literę D
        d_eligible_etat = [pk for pk in d_prac_pks if pk not in nieobecni_pks]
        d_eligible_apt = [apt.pk for apt in apt_pracownicy if (apt.grupa or '').upper().startswith(litera_d)]

        # Właściwy przydział, według tych samych zasad co dla zmian I–III
        d_akt_assignments, d_uzyci_etat, d_uzyci_apt = _rozwiaz_bucket(
            d_eligible_etat, d_eligible_apt, d_shift_acts
        )

        # Kto został bez miejsca
        d_unassigned = {pk for pk in d_eligible_etat if pk not in d_uzyci_etat}
        d_unassigned_apt = {pk for pk in d_eligible_apt if pk not in d_uzyci_apt}

        # Zbuduj wynik zmiany D
        d_result: dict = {}
        for apk, _, _ in sorted(d_shift_acts, key=lambda x: akt_cache[x[0]].nazwa):
            workers = d_akt_assignments.get(apk, [])
            cap, godziny_d = d_akt_meta[apk]
            akt = akt_cache[apk]
            d_result[str(apk)] = {
                'nazwa': akt.nazwa,
                'dzial': akt.dzial,
                'wymagana': cap,
                'pracownicy': workers,
                'godziny': {str(h): v for h, v in sorted(godziny_d.items())},
            }

        # Fillers D (ta sama logika co zmiana 1/2/3)
        d_fillers: list[dict] = []
        for wpk in d_unassigned:
            obj = pk_to_p[wpk]
            powod_d = ('capacity' if d_shift_akt_pks and any(
                _pasuje_do_aktywnosci(obj, _norm(akt_cache[apk].nazwa), akt_cache[apk].dzial)
                or apk in komp_map.get(wpk, set())
                or worker_group_score.get((wpk, apk), 0.0) > 0
                for apk in d_shift_akt_pks
            ) else ('no_activities' if not d_shift_akt_pks else 'no_match'))
            d_fillers.append({'pk': wpk, 'imie': obj.imie, 'nazwisko': obj.nazwisko,
                              'zmiana_grupa': obj.zmiana_grupa,
                              'nieobecny': False, 'powod': powod_d,
                              'sektor': _sektor(obj.arkusz),
                              'wynik': None, 'zapychacz': True, 'apt': False})
        # Nieobecni D → fillers z flagą
        for p in d_pracownicy:
            if p.pk in nieobecni_pks and p.pk not in globally_absent_shown:
                d_fillers.append({'pk': p.pk, 'imie': p.imie, 'nazwisko': p.nazwisko,
                                  'zmiana_grupa': p.zmiana_grupa,
                                  'nieobecny': True, 'powod': 'nieobecny',
                                  'sektor': _sektor(p.arkusz),
                                  'wynik': None, 'zapychacz': True, 'apt': False})
                globally_absent_shown.add(p.pk)
        # Agencyjni bez miejsca. „capacity” = pasują, ale brakło miejsc, „no_match” = nic nie pasuje
        for apt_pk in d_unassigned_apt:
            obj = apt_pk_to_p[apt_pk]
            powod_apt_d = ('capacity' if any(comp_apt.get((apt_pk, apk), 0.0) > 0 for apk in d_shift_akt_pks)
                           else 'no_match')
            d_fillers.append({'pk': apt_pk, 'imie': obj.imie, 'nazwisko': obj.nazwisko,
                              'zmiana_grupa': obj.grupa,
                              'nieobecny': False, 'powod': powod_apt_d,
                              'wynik': None, 'zapychacz': True, 'apt': True})
        # Zbierz wszystkich bez miejsca w jedną pozycję i policz powody
        if d_fillers:
            d_powody = {
                'nieobecny': sum(1 for f in d_fillers if f.get('nieobecny')),
                'capacity':  sum(1 for f in d_fillers if f.get('powod') == 'capacity'),
                'no_match':  sum(1 for f in d_fillers if f.get('powod') == 'no_match'),
            }
            d_result['__fillers__'] = {
                'nazwa': '(bez przypisanej aktywności)',
                'dzial': '',
                'wymagana': len(d_fillers),
                'pracownicy': sorted(d_fillers, key=lambda w: (w['nazwisko'], w['imie'])),
                'powody': d_powody,
                'godziny': {},
            }

        # Wynik zmiany D zapisany pod kluczem "4"
        result['4'] = d_result

    # ═══ KROK 8: uzupełnienie wolnych miejsc ═══
    # Jeśli po głównym przydziale zostały luki, próbujemy je wypełnić osobami bez wpisanej
    # zmiany, a potem pracownikami agencyjnymi.
    # === POST-PROCESSING: pracownicy "bez zmiany" wypełniają pozostałą pojemność zmian 1-3 ===
    # P1 nie ma tu zastosowania (brak przypisanej zmiany) — zwolnieni z twardego filtra,
    # ale nadal kosztowani przez P2/P3 jak każdy inny pracownik etatowy. Rozwiązywane jako
    # flow na resztkowej pojemności każdej zmiany (globalnie optymalne wypełnienie luk,
    # nie zachłanne "największa luka pierwsza" jak w poprzedniej wersji algorytmu).
    bez_zmiany_prac = [
        p for p in pracownicy
        if not (p.zmiana or '').strip() and not (p.zmiana_grupa or '').strip()
    ]
    unassigned_bz_pks: set[int] = {p.pk for p in bez_zmiany_prac if p.pk not in nieobecni_pks}

    if unassigned_bz_pks:
        for zmiana_str in ['1', '2', '3']:
            if zmiana_str not in result:
                continue
            # Ile miejsc zostało wolnych PO głównym przebiegu etat+APT tej zmiany —
            # przeliczane na nowo w każdej iteracji, bo poprzednia iteracja (inna zmiana)
            # mogła nie zmienić nic tutaj, ale kolejność zmian 1→2→3 musi być zachowana
            # (pracownik "bez zmiany" zużyty w zmianie 1 nie może też trafić do zmiany 2).
            residual_spec = []
            for akt_key, akt_data in result[zmiana_str].items():
                if akt_key == '__fillers__':
                    continue
                residual = akt_data['wymagana'] - len(akt_data['pracownicy'])
                if residual > 0:
                    residual_spec.append({'pk': int(akt_key), 'capacity': residual})
            if not residual_spec:
                continue  # ta zmiana jest już w pełni obsadzona, nie ma czego szukać

            bz_spec = [{'key': pk} for pk in unassigned_bz_pks]
            bz_wynik = przydzial_flow.rozwiaz_zmiane(bz_spec, residual_spec, _koszt_etat)
            for akt_pk_bz, przydzieleni in bz_wynik.items():
                if not przydzieleni:
                    continue
                akt_key_bz = str(akt_pk_bz)
                for pk, koszt in przydzieleni:
                    result[zmiana_str][akt_key_bz]['pracownicy'].append(
                        _worker_dict(pk, pk_to_p[pk], koszt, apt=False)
                    )
                    unassigned_bz_pks.discard(pk)
                result[zmiana_str][akt_key_bz]['pracownicy'].sort(
                    key=lambda w: (-w['kompetencja_uzyta'], w['nazwisko'])
                )

    # Osoba z agencji, dla której zabrakło miejsca na jej zmianie, może tu trafić na inną
    # zmianę I-III. Wtedy znika z listy nieprzydzielonych, żeby nie widnieć w dwóch miejscach.
    # === POST-PROCESSING 2: pozostali (jeszcze nieużyci) pracownicy APT wypełniają resztę ===
    # Każdy pracownik APT może zostać przydzielony dokładnie raz w całym dniu — śledzone
    # globalnie po wszystkich bucketach (1/2/3/4), nie tylko w obrębie tego przebiegu.
    apt_globally_used: set[int] = {
        int(w['pk'])
        for zk in ('1', '2', '3', '4')
        for akt_key, akt in result.get(zk, {}).items()
        if akt_key != '__fillers__'  # filler = bez miejsca, więc wciąż dostępny
        for w in akt.get('pracownicy', [])
        if w.get('apt')
    }
    apt_dobrani: set[int] = set()  # APT, którzy dostali miejsce dopiero w tym kroku

    for zmiana_str in ['1', '2', '3']:
        if zmiana_str not in result:
            continue
        residual_spec = []
        for akt_key, akt_data in result[zmiana_str].items():
            if akt_key == '__fillers__':
                continue
            residual = akt_data['wymagana'] - len(akt_data['pracownicy'])
            if residual > 0:
                residual_spec.append({'pk': int(akt_key), 'capacity': residual})
        if not residual_spec:
            continue

        # APT jeszcze nieużyty w ŻADNYM bucketcie (main loop 1/2/3/4 ani wcześniejszy
        # przebieg tej samej pętli dla innej zmiany_str — apt_globally_used aktualizowane niżej)
        pozostali_apt = [apt.pk for apt in apt_pracownicy if apt.pk not in apt_globally_used]
        if not pozostali_apt:
            continue
        apt_spec = [{'key': pk} for pk in pozostali_apt]
        apt_wynik = przydzial_flow.rozwiaz_zmiane(apt_spec, residual_spec, _koszt_apt)
        for akt_pk_a, przydzieleni in apt_wynik.items():
            if not przydzieleni:
                continue
            akt_key_a = str(akt_pk_a)
            for pk, koszt in przydzieleni:
                result[zmiana_str][akt_key_a]['pracownicy'].append(
                    _worker_dict(pk, apt_pk_to_p[pk], koszt, apt=True)
                )
                apt_globally_used.add(pk)
                apt_dobrani.add(pk)
            result[zmiana_str][akt_key_a]['pracownicy'].sort(
                key=lambda w: (-w['kompetencja_uzyta'], w['nazwisko'])
            )

    # Usuń dobranych APT z list nieprzydzielonych i popraw liczniki powodów
    if apt_dobrani:
        for zk in ('1', '2', '3', '4'):
            sekcja = result.get(zk, {}).get('__fillers__')
            if not sekcja:
                continue
            pozostali = [f for f in sekcja['pracownicy']
                         if not (f.get('apt') and f['pk'] in apt_dobrani)]
            if not pozostali:
                del result[zk]['__fillers__']
                continue
            sekcja['pracownicy'] = pozostali
            sekcja['wymagana'] = len(pozostali)
            sekcja['powody'] = {
                'nieobecny': sum(1 for f in pozostali if f.get('nieobecny')),
                'capacity':  sum(1 for f in pozostali if f.get('powod') == 'capacity'),
                'no_match':  sum(1 for f in pozostali if f.get('powod') == 'no_match'),
            }

    # ═══ KROK 9: lista osób bez miejsca i ostrzeżenia ═══
    # Pracownicy "bez zmiany" bez żadnego dopasowania + nieobecni bez zmiany + osoby z pustą
    # lub nieznaną literą zmiany → sekcja "0"
    bez_zmiany_remaining = [
        p for p in bez_zmiany_prac
        if p.pk in unassigned_bz_pks or p.pk in nieobecni_pks
    ]
    # Osoby, których nie ma jeszcze nigdzie w wyniku: mają pustą lub nieznaną literę zmiany
    # (albo są z agencji i brygady D, a zmiany D dziś nie ma). Bez tego zniknęłyby bez śladu.
    pokazani = {
        (bool(w.get('apt')), w['pk'])
        for zmiana_dane in result.values()
        for akt_dane in zmiana_dane.values()
        for w in akt_dane['pracownicy']
    } | {(False, p.pk) for p in bez_zmiany_remaining}
    litery = list(litera_map.values())
    pominieci = [
        {'pk': p.pk, 'imie': p.imie, 'nazwisko': p.nazwisko,
         'zmiana_grupa': p.zmiana_grupa or p.zmiana, 'nieobecny': p.pk in nieobecni_pks,
         'powod': 'nieobecny' if p.pk in nieobecni_pks else 'no_shift',
         'sektor': _sektor(p.arkusz),
         'wynik': None, 'zapychacz': True, 'apt': False}
        for p in pracownicy if (False, p.pk) not in pokazani
    ] + [
        {'pk': a.pk, 'imie': a.imie, 'nazwisko': a.nazwisko,
         'zmiana_grupa': a.grupa, 'nieobecny': False,
         'powod': ('no_match' if any(przydzial_flow.apt_pasuje_zmiana(a, lit) for lit in litery)
                   else 'no_shift'),
         'wynik': None, 'zapychacz': True, 'apt': True}
        for a in apt_pracownicy if (True, a.pk) not in pokazani
    ]
    # Ta sama budowa wpisu co na innych zmianach, dzięki temu strona wyników ich nie odróżnia
    if bez_zmiany_remaining or pominieci:
        bz_fillers = sorted(pominieci + [
            {'pk': p.pk, 'imie': p.imie, 'nazwisko': p.nazwisko,
             'zmiana_grupa': '', 'nieobecny': p.pk in nieobecni_pks,
             'powod': 'nieobecny' if p.pk in nieobecni_pks else 'no_match',
             'sektor': _sektor(p.arkusz),
             'wynik': None, 'zapychacz': True, 'apt': False}
            for p in bez_zmiany_remaining
        ], key=lambda w: (w['nazwisko'], w['imie']))
        result['0'] = {
            '__fillers__': {
                'nazwa': '(bez przypisanej aktywności)',
                'dzial': '',
                'wymagana': len(bz_fillers),
                'pracownicy': bz_fillers,
                'powody': {
                    'nieobecny': sum(1 for f in bz_fillers if f['nieobecny']),
                    'capacity': 0,
                    'no_match': sum(1 for f in bz_fillers if f['powod'] == 'no_match'),
                    'no_shift': sum(1 for f in bz_fillers if f['powod'] == 'no_shift'),
                },
                'godziny': {},
            }
        }

    # Ostrzeżenia z crosswalku (P2, strefa niepewności 0.70-0.85) — jeśli żadne nie
    # wystąpiło, nie zaśmiecamy JSON-a pustą listą pod niepotrzebnym kluczem
    if ostrzezenia_dzialow:
        result['__ostrzezenia_dzialow__'] = ostrzezenia_dzialow

    return result


# ── Od tego miejsca: obsługa przycisków i stron (algorytm jest powyżej) ──────────


# Wywołuje algorytm przydziału i zapisuje/aktualizuje PrzydzialDzienny dla planu
@hr_lub_kierownik
def przydziel_plan(request, pk):
    if request.method != 'POST':
        return redirect('pracownicy:plany_lista')
    plan = get_object_or_404(PlanDzienny, pk=pk)
    # Brak pracowników = niemożliwy przydział
    if not Pracownik.objects.exists():
        messages.error(request, 'Brak pracowników w bazie — najpierw zaimportuj pracowników.')
        return redirect('pracownicy:plany_lista')
    try:
        dane = _wykonaj_przydzial(plan)
        # update_or_create: jeśli plan miał już przydział — nadpisuje go nowym
        PrzydzialDzienny.objects.update_or_create(plan=plan, defaults={'dane': dane})
        messages.success(request, f'Przydzielono pracowników do planu „{plan.nazwa_pliku}".')
    except Exception as exc:
        messages.error(request, f'Błąd przydziału: {exc}')
        return redirect('pracownicy:plany_lista')
    return redirect('pracownicy:wyniki_przydzialu', pk=pk)


# Etykiety zmian wyświetlane w nagłówkach sekcji na stronie wyników
ZMIANA_NAZWA = {
    0: 'Bez przypisanej zmiany',
    1: 'Zmiana I (6–13)',
    2: 'Zmiana II (14–21)',
    3: 'Zmiana III (22–5)',
    4: 'Zmiana D (PRASA/KDR)',
}


# Ta funkcja nie zmienia przydziału. Układa zapisany wynik w tabele, liczy podsumowania
# i przygotowuje dane do okienek ze szczegółami (kliknięcie w osobę, czynność lub dział).
# Ostrzeżenia o podobnych nazwach działów pokazuje osobno, nad podsumowaniem.
# Wyświetla wyniki przydziału: tabele z pracownikami per zmiana i aktywność + dane do modali
@hr_lub_kierownik
def wyniki_przydzialu(request, pk):
    plan = get_object_or_404(PlanDzienny, pk=pk)
    try:
        przydzial = plan.przydzial
    except PrzydzialDzienny.DoesNotExist:
        messages.info(request, 'Ten plan nie ma jeszcze przydziału. Kliknij „Przypisz pracowników".')
        return redirect('pracownicy:plany_lista')

    zmiany_dane: dict = {}
    for zmiana_str, akt_dict in przydzial.dane.items():
        if not zmiana_str.isdigit():
            continue  # klucz techniczny (__ostrzezenia_dzialow__), a nie numer zmiany
        zmiana_int = int(zmiana_str)
        dzialy_org: dict = {}
        total_pracownicy = total_fillers = 0

        for akt_key, akt_data in akt_dict.items():
            n = len(akt_data['pracownicy'])
            akt_data['przydzielono'] = n
            akt_data['modal_klucz'] = f'{zmiana_int}-{akt_key}'  # łączy przycisk z danymi okienka
            # kompletny = True jeśli przydzielono co najmniej tylu ile wymagano
            akt_data['kompletny'] = (n >= akt_data.get('wymagana', n))

            if akt_key == '__fillers__':
                akt_data['dzial'] = ''
                total_fillers += n
                prac = akt_data['pracownicy']
                # Uzupełnij sektor z DB dla starych JSON które go nie mają (backward compat)
                etat_prac = [p for p in prac if not p.get('apt')]
                missing_sektor_pks = [p['pk'] for p in etat_prac if 'sektor' not in p]
                if missing_sektor_pks:
                    arkusz_map = dict(
                        Pracownik.objects.filter(pk__in=missing_sektor_pks)
                        .values_list('pk', 'arkusz')
                    )
                    for p in etat_prac:
                        if 'sektor' not in p:
                            p['sektor'] = _sektor(arkusz_map.get(p['pk'], ''))
                akt_data['pracownicy_etat'] = etat_prac
                akt_data['pracownicy_apt_list'] = [p for p in prac if p.get('apt')]
                dzialy_org.setdefault('(bez przypisanej aktywności)', []).append(akt_data)
            else:
                dzial = akt_data['dzial'] or '(bez działu)'
                dzialy_org.setdefault(dzial, []).append(akt_data)
                total_pracownicy += n

        # Sortuj aktywności alfabetycznie w każdym dziale
        for lst in dzialy_org.values():
            lst.sort(key=lambda x: x['nazwa'])

        # Sekcja fillers zawsze na końcu (po wszystkich działach)
        dzialy_sorted = {k: v for k, v in sorted(dzialy_org.items())
                         if k != '(bez przypisanej aktywności)'}
        if '(bez przypisanej aktywności)' in dzialy_org:
            dzialy_sorted['(bez przypisanej aktywności)'] = dzialy_org['(bez przypisanej aktywności)']

        zmiany_dane[zmiana_int] = {
            'nazwa': ZMIANA_NAZWA.get(zmiana_int, f'Zmiana {zmiana_int}'),
            'dzialy': dzialy_sorted,
            'total_pracownicy': total_pracownicy,
            'total_fillers': total_fillers,
        }

    # Kolejność godzin dla każdej zmiany (zmiana III przekracza północ)
    _zmiana_godziny = {
        1: [6, 7, 8, 9, 10, 11, 12, 13],
        2: [14, 15, 16, 17, 18, 19, 20, 21],
        3: [22, 23, 0, 1, 2, 3, 4, 5],
    }
    # Godziny D: wyznacz dynamicznie z rzeczywistych danych (D może mieć różne godziny)
    if 4 in zmiany_dane:
        _d_hours: set[int] = set()
        for _akts_d in zmiany_dane[4]['dzialy'].values():
            for _akt_d in _akts_d:
                for _h_str, _v in (_akt_d.get('godziny') or {}).items():
                    if _v > 0:
                        _d_hours.add(int(_h_str))
        # Sortuj godziny chronologicznie (godziny < 6 to "jutro" — przekształć na +24 dla sortowania)
        _zmiana_godziny[4] = sorted(_d_hours, key=lambda h: h if h >= 6 else h + 24)

    # Dodaj godziny_ordered (lista [[godzina, wymagane_osoby], ...]) do każdej aktywności
    for zmiana_int, zd in zmiany_dane.items():
        hour_order = _zmiana_godziny.get(zmiana_int, [])
        for aktywnosci in zd['dzialy'].values():
            for akt_data in aktywnosci:
                g = akt_data.get('godziny') or {}
                akt_data['godziny_ordered'] = [
                    [h, g.get(str(h), 0.0)] for h in hour_order
                ]

    # Mapowanie nazwa_działu → kod strefy (do kolorowania sekcji w UI)
    all_dzialy: set[str] = set()
    for zd in zmiany_dane.values():
        all_dzialy.update(zd['dzialy'].keys())
    dzial_dept = {d: _dept_for_dzial(d) for d in all_dzialy}

    litera_map = KonfiguracjaZmian.pobierz().jako_slownik()

    # --- Przygotowanie danych JSON dla modali ---
    # (bezpiecznie osadzone w szablonie przez {{ zmienna|json_script:"id" }})
    _db_akt_names = set(Aktywnosc.objects.values_list('nazwa', flat=True))

    # Zbierz PKi wszystkich pracowników etatowych z planu
    all_plan_worker_pks: set[int] = set()
    for _zd in zmiany_dane.values():
        for _akts in _zd['dzialy'].values():
            for _akt in _akts:
                for _p in _akt.get('pracownicy', []):
                    if not _p.get('apt'):
                        all_plan_worker_pks.add(_p['pk'])

    # Top 4 kompetencje per pracownik (posortowane wg wyniku desc) — wyświetlane w modalu pracownika
    worker_top_komp: dict[int, list[dict]] = {}
    if all_plan_worker_pks:
        _komp_rows = (KompetencjaPracownika.objects
                      .filter(pracownik_id__in=all_plan_worker_pks, wynik__gt=0)
                      .select_related('aktywnosc')
                      .order_by('pracownik_id', '-wynik'))
        # Grupuj kompetencje per pracownik (posortowane już po pracowniku i wyniku)
        _cur_pk: int | None = None
        _cur_lst: list = []
        for _k in _komp_rows:
            if _k.pracownik_id != _cur_pk:
                if _cur_pk is not None:
                    worker_top_komp[_cur_pk] = _cur_lst
                _cur_pk = _k.pracownik_id
                _cur_lst = []
            if len(_cur_lst) < 4:
                _cur_lst.append({'nazwa': _k.aktywnosc.nazwa, 'wynik': float(_k.wynik)})
        if _cur_pk is not None:
            worker_top_komp[_cur_pk] = _cur_lst

    # worker_data: "etat-5" / "apt-5" → dane wyświetlane w modalu kliknięcia na badge pracownika.
    # Etatowi i APT są w osobnych tabelach i mogą mieć ten sam numer, stąd przedrostek w kluczu.
    # Kompetencje i rankingi dotyczą tylko etatowych, więc dla APT zostają puste.
    worker_data: dict[str, dict] = {}
    for _zd in zmiany_dane.values():
        for _akts in _zd['dzialy'].values():
            for _akt in _akts:
                for _p in _akt.get('pracownicy', []):
                    _apt = bool(_p.get('apt'))
                    _klucz = f"{'apt' if _apt else 'etat'}-{_p['pk']}"
                    if _klucz not in worker_data:
                        worker_data[_klucz] = {
                            'imie': _p['imie'],
                            'nazwisko': _p['nazwisko'],
                            'zmiana_grupa': _p.get('zmiana_grupa') or '',
                            'wynik': _p.get('wynik'),
                            'top_komp': [] if _apt else worker_top_komp.get(_p['pk'], []),
                        }

    # Konwertuje listę grup procesowych na format używany w modalu aktywności
    def _groups_to_info(groups: list[dict]) -> list[dict]:
        return [
            {
                'nr': _g['nr'],
                'nazwa': _g['nazwa'],
                # w_db=True → czynność zielona w modalu (istnieje jako aktywność w DB)
                'czynnosci': [
                    {'nazwa': _c, 'w_db': _c in _db_akt_names}
                    for _c in _g['czynnosci']
                ],
            }
            for _g in groups
        ]

    # modal_data: "zmiana-pk_aktywności" (np. "2-10") → {grupy procesowe + pracownicy z wynikami}
    # Sama nazwa nie wystarczy: ta sama czynność bywa na kilku zmianach i w kilku działach
    # Używane przez kliknięcie na nazwę aktywności (przycisk .akt-modal-trigger)
    modal_data: dict[str, dict] = {}
    _grupy_cache: dict[str, list] = {}  # grupy zależą tylko od nazwy, więc liczymy je raz
    for _zd in zmiany_dane.values():
        for _akts in _zd['dzialy'].values():
            for _akt in _akts:
                _nazwa = _akt.get('nazwa', '')
                if not _nazwa or _nazwa == '(bez przypisanej aktywności)':
                    continue
                if _nazwa not in _grupy_cache:
                    _grupy_cache[_nazwa] = _groups_to_info(_find_all_groups(_nazwa))
                # Tylko pracownicy którzy mają wynik (score z macierzy) — do wyświetlenia w modalu
                _workers_scored = [
                    {
                        'pk': _p['pk'],
                        'imie': _p['imie'],
                        'nazwisko': _p['nazwisko'],
                        'zmiana_grupa': _p.get('zmiana_grupa') or '',
                        'wynik': _p['wynik'],
                        'top_komp': [] if _p.get('apt') else worker_top_komp.get(_p['pk'], []),
                    }
                    for _p in _akt.get('pracownicy', []) if _p.get('wynik')
                ]
                modal_data[_akt['modal_klucz']] = {
                    'zmiana': _zd['nazwa'],
                    'groups': _grupy_cache[_nazwa],
                    'workers': _workers_scored,
                }

    # Oblicz rankingi pracowników w grupach procesowych (wyświetlane w modalu pracownika)
    _db_akt_pk_map = {a.nazwa: a.pk for a in Aktywnosc.objects.only('pk', 'nazwa')}
    _gpk_to_g: dict[int, dict] = {}
    for _g in _GP:
        for _c in _g['czynnosci']:
            _pk2 = _db_akt_pk_map.get(_c)
            if _pk2:
                _gpk_to_g[_pk2] = _g

    # Akumuluj sumy wyników per (pracownik, numer_grupy) do obliczenia średniej
    _wpk_grp_sums: dict[tuple, float] = {}
    _wpk_grp_cnts: dict[tuple, int] = {}
    for _row in (KompetencjaPracownika.objects
                 .filter(aktywnosc_id__in=_gpk_to_g.keys(), wynik__gt=0)
                 .values('pracownik_id', 'aktywnosc_id', 'wynik')):
        _g2 = _gpk_to_g.get(_row['aktywnosc_id'])
        if not _g2:
            continue
        _key2 = (_row['pracownik_id'], _g2['nr'])
        _wpk_grp_sums[_key2] = _wpk_grp_sums.get(_key2, 0.0) + float(_row['wynik'])
        _wpk_grp_cnts[_key2] = _wpk_grp_cnts.get(_key2, 0) + 1

    # Ranking per grupa: numer_grupy → [(worker_pk, avg)] posortowane malejąco
    _grp_rankings: dict[int, list] = {}
    for (_wpk2, _gnr), _s in _wpk_grp_sums.items():
        _avg2 = round(_s / _wpk_grp_cnts[(_wpk2, _gnr)], 1)
        _grp_rankings.setdefault(_gnr, []).append((_wpk2, _avg2))
    for _gnr in _grp_rankings:
        _grp_rankings[_gnr].sort(key=lambda x: -x[1])

    _grp_info_map = {_g['nr']: _g for _g in _GP}
    # Dla każdego pracownika z planu: lista grup z jego pozycją w rankingu
    _worker_grp_ranks: dict[int, list] = {}
    for _gnr, _ranking in _grp_rankings.items():
        for _rank, (_wpk2, _avg2) in enumerate(_ranking, 1):
            if _wpk2 not in all_plan_worker_pks:
                continue
            _worker_grp_ranks.setdefault(_wpk2, []).append({
                'nr': _gnr,
                'nazwa': _grp_info_map[_gnr]['nazwa'],
                'rank': _rank,
                'score': _avg2,
            })
    # Sortuj rankingi pracownika malejąco po score (najlepsza grupa na górze)
    for _wpk2 in _worker_grp_ranks:
        _worker_grp_ranks[_wpk2].sort(key=lambda x: -x['score'])

    # Dołącz rankingi grup do danych pracownika
    for _klucz, _wdata in worker_data.items():
        _typ, _nr = _klucz.split('-')
        _wdata['group_rankings'] = _worker_grp_ranks.get(int(_nr), []) if _typ == 'etat' else []

    # dzial_modal_data: nazwa_działu → grupy procesowe wszystkich aktywności tego działu
    # Używane przez kliknięcie na nagłówek działu (.dzial-modal-trigger)
    dzial_modal_data: dict[str, dict] = {}
    # Przejdź po wszystkich działach ze wszystkich zmian. Każdy dział opisujemy tylko raz
    for _zd in zmiany_dane.values():
        for _dzial_nazwa, _akts_d in _zd['dzialy'].items():
            if _dzial_nazwa in dzial_modal_data or _dzial_nazwa == '(bez przypisanej aktywności)':
                continue
            _groups_for_dzial: dict[int, dict] = {}
            # Zbierz grupy procesowe czynności tego działu, bez powtórzeń
            for _akt_d in _akts_d:
                _an = _akt_d.get('nazwa', '')
                for _grp_d in _find_all_groups(_an):
                    if _grp_d['nr'] not in _groups_for_dzial:
                        _groups_for_dzial[_grp_d['nr']] = {
                            'nr': _grp_d['nr'],
                            'nazwa': _grp_d['nazwa'],
                            # w_db: czy czynność z grupy istnieje w naszej bazie
                            'czynnosci': [
                                {'nazwa': _c, 'w_db': _c in _db_akt_names}
                                for _c in _grp_d['czynnosci']
                            ],
                        }
            dzial_modal_data[_dzial_nazwa] = {
                'groups': sorted(_groups_for_dzial.values(), key=lambda x: x['nr']),
            }

    # Komplet danych dla strony wyników. Zmiana „0” (bez zmiany) zawsze na końcu
    return render(request, 'pracownicy/wyniki_przydzialu.html', {
        'plan': plan,
        'przydzial': przydzial,
        'zmiany_dane': dict(sorted(zmiany_dane.items(), key=lambda x: (x[0] == 0, x[0]))),
        'dzial_dept': dzial_dept,
        'litera_map': litera_map,
        'ostrzezenia_dzialow': przydzial.dane.get('__ostrzezenia_dzialow__', []),
        # Dane JSON dla modali — bezpiecznie osadzone przez json_script w szablonie
        'modal_data': modal_data,
        'worker_data': worker_data,
        'dzial_data': dzial_modal_data,
    })


# Pobiera wynik przydziału jako sformatowany plik Excel (podsumowanie + szczegóły)
@hr_lub_kierownik
def eksport_przydzialu_xlsx(request, pk):
    plan = get_object_or_404(PlanDzienny, pk=pk)
    try:
        przydzial = plan.przydzial
    except PrzydzialDzienny.DoesNotExist:
        messages.info(request, 'Ten plan nie ma jeszcze przydziału. Kliknij „Przypisz pracowników".')
        return redirect('pracownicy:plany_lista')

    wb = buduj_skoroszyt(
        plan, przydzial.dane,
        litera_map=KonfiguracjaZmian.pobierz().jako_slownik(),
        wygenerowano=przydzial.data_przydzialu,
    )
    # Nazwa pliku bez rozszerzenia źródła i znaków niedozwolonych w nagłówku
    baza = re.sub(r'[^\w\-]+', '_', plan.nazwa_pliku.rsplit('.', 1)[0], flags=re.ASCII).strip('_') or f'plan_{plan.pk}'
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="przydzial_{baza}.xlsx"'
    wb.save(response)
    return response
