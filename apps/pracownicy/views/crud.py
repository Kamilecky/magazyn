# ==============================================================================
# DLA MANAGERA | Listy, podgląd i usuwanie
# ------------------------------------------------------------------------------
# Co robi: obsługuje listę pracowników (z filtrami), listę planów i listę APT.
# CRUD to skrót od: utwórz, odczytaj, zmień, usuń. Tworzeniem zajmuje się import.
# Bezpieczeństwo: usuwać może tylko administrator i nie da się tego zrobić samym
# wejściem na adres. Potrzebne jest kliknięcie przycisku (żądanie POST).
# ==============================================================================

"""Listy, podgląd i usuwanie pracowników / planów dziennych — bez logiki importu i przydziału."""
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, Prefetch, Q
from django.db.models.functions import Length
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.konta.decorators import hr_lub_kierownik, wymaga_roli
from ..models import AbsencjaPracownika, KompetencjaPracownika, PlanDzienny, Pracownik, PracownikAPT
from .utils import _page_range

# ── Pracownicy ─────────────────────────────────────────────────────────────────

# Kolejność zakładek arkuszy na liście pracowników
_ARKUSZ_KOLEJNOSC = [
    'Struktura IN', 'Struktura IB', 'Struktura OB', 'Struktura FF', 'Struktura ZW', 'Struktura PR',
]
# Skrótowe etykiety zakładek (wyświetlane w UI)
_ARKUSZ_SKROT = {
    'Struktura IN': 'IN', 'Struktura IB': 'IB', 'Struktura OB': 'OB',
    'Struktura FF': 'FF', 'Struktura ZW': 'ZW', 'Struktura PR': 'PR',
}
# Osoby spoza pliku struktury mają pusty arkusz. Pusta wartość w adresie znaczy „Wszystkie”,
# więc zakładka „Inne” potrzebuje własnej
_ARKUSZ_INNE = 'inne'


# Lista pracowników z filtrowaniem, wyszukiwaniem i paginacją (50 na stronę)
@hr_lub_kierownik
def lista(request):
    # Parametry wyszukiwania i filtrowania z URL
    q         = request.GET.get('q', '').strip()        # szukaj po imieniu/nazwisku
    arkusz_q  = request.GET.get('arkusz', '').strip()   # filtr zakładki arkusza
    nieobecni = request.GET.get('nieobecni', '') == '1' # pokaż tylko nieobecnych
    show_etat = request.GET.get('show_etat', '') == '1' # filtr: tylko etatowi
    show_apt  = request.GET.get('show_apt',  '') == '1' # filtr: tylko APT

    # Filtry kolumnowe (zaawansowane wyszukiwanie w tabeli)
    f_nr         = request.GET.get('f_nr', '').strip()
    f_nazwisko   = request.GET.get('f_nazwisko', '').strip()
    f_imie       = request.GET.get('f_imie', '').strip()
    f_stanowisko = request.GET.get('f_stanowisko', '').strip()
    f_strefa     = request.GET.get('f_strefa', '').strip()
    f_dzial      = request.GET.get('f_dzial', '').strip()
    f_zmiana     = request.GET.get('f_zmiana', '').strip()
    f_zmiana_gr  = request.GET.get('f_zmiana_gr', '').strip()
    f_przelozony = request.GET.get('f_przelozony', '').strip()

    # Główne zapytanie z anotacjami i prefetch — zoptymalizowane aby unikać N+1 zapytań
    qs = (Pracownik.objects
          .annotate(
              liczba_kompetencji=Count('kompetencje', distinct=True),
              liczba_absencji=Count('absencje', distinct=True),
              # Długość nr_ewidencyjny do sortowania (NULL-y na końcu, potem rosnąco po długości)
              nr_len=Length('nr_ewidencyjny'),
          )
          .prefetch_related(
              # absencje_lista: wszystkie absencje pracownika pobrane w jednym zapytaniu
              Prefetch('absencje',
                       queryset=AbsencjaPracownika.objects.order_by('data'),
                       to_attr='absencje_lista'),
              # kompetencje_lista: top kompetencje posortowane malejąco po wyniku
              Prefetch('kompetencje',
                       queryset=KompetencjaPracownika.objects
                           .filter(wynik__gt=0)
                           .select_related('aktywnosc')
                           .order_by('-wynik'),
                       to_attr='kompetencje_lista'),
          )
          .order_by(
              F('nr_len').asc(nulls_last=True),
              F('nr_ewidencyjny').asc(nulls_last=True),
              'nazwisko', 'imie',
          ))

    # Filtr tekstowy: szukaj w imieniu LUB nazwisku (case-insensitive)
    if q:
        qs = qs.filter(Q(nazwisko__icontains=q) | Q(imie__icontains=q))
    if arkusz_q:
        qs = qs.filter(arkusz='' if arkusz_q == _ARKUSZ_INNE else arkusz_q)
    # Filtr nieobecnych: tylko pracownicy z co najmniej jedną absencją
    if nieobecni:
        qs = qs.filter(liczba_absencji__gt=0)

    # Filtry kolumnowe — każdy filtr zawęża wyniki (logiczne AND)
    if f_nr:         qs = qs.filter(nr_ewidencyjny__icontains=f_nr)
    if f_nazwisko:   qs = qs.filter(nazwisko__icontains=f_nazwisko)
    if f_imie:       qs = qs.filter(imie__icontains=f_imie)
    if f_stanowisko: qs = qs.filter(stanowisko__icontains=f_stanowisko)
    if f_strefa:     qs = qs.filter(strefa__icontains=f_strefa)
    if f_dzial:      qs = qs.filter(dzial__icontains=f_dzial)
    if f_zmiana:     qs = qs.filter(zmiana__icontains=f_zmiana)
    if f_zmiana_gr:  qs = qs.filter(zmiana_grupa__icontains=f_zmiana_gr)
    if f_przelozony: qs = qs.filter(przelozony__icontains=f_przelozony)

    # Filtr przynależności: APT mają departament zaczynający się od "APT"
    if show_etat and not show_apt:
        qs = qs.exclude(departament__iregex=r'^APT')
    elif show_apt and not show_etat:
        qs = qs.filter(departament__iregex=r'^APT')

    # Oblicz liczby pracowników per arkusz dla zakładek filtrowania
    base_qs = Pracownik.objects
    if q:
        base_qs = base_qs.filter(Q(nazwisko__icontains=q) | Q(imie__icontains=q))
    if nieobecni:
        base_qs = base_qs.annotate(la=Count('absencje', distinct=True)).filter(la__gt=0)

    arkusze_counts = {
        row['arkusz']: row['n']
        for row in base_qs.values('arkusz').annotate(n=Count('id'))
    }
    # Zbuduj listę zakładek w określonej kolejności (IB/OB/FF/ZW/PR)
    arkusze_tabs = []
    for ark in _ARKUSZ_KOLEJNOSC:
        if ark in arkusze_counts:
            arkusze_tabs.append({
                'value': ark,
                'skrot': _ARKUSZ_SKROT.get(ark, ark),
                'count': arkusze_counts[ark],
            })
    # Pozostałe arkusze (spoza standardowej kolejności) na końcu
    for ark, cnt in arkusze_counts.items():
        if ark not in _ARKUSZ_KOLEJNOSC:
            arkusze_tabs.append({'value': ark or _ARKUSZ_INNE, 'skrot': ark or 'Inne', 'count': cnt})

    # Zakoduj aktualne filtry jako parametry URL — do linków paginacji
    col_filters = {
        'f_nr': f_nr, 'f_nazwisko': f_nazwisko, 'f_imie': f_imie,
        'f_stanowisko': f_stanowisko, 'f_strefa': f_strefa, 'f_dzial': f_dzial,
        'f_zmiana': f_zmiana, 'f_zmiana_gr': f_zmiana_gr, 'f_przelozony': f_przelozony,
    }
    _fp = {k: v for k, v in [
        ('q', q), ('arkusz', arkusz_q), ('nieobecni', '1' if nieobecni else ''),
        ('show_etat', '1' if show_etat else ''), ('show_apt', '1' if show_apt else ''),
        *col_filters.items(),
    ] if v}
    filter_params = urlencode(_fp)

    # Paginacja: 50 pracowników na stronę
    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page', 1))
    pr, pr_start, pr_end = _page_range(page_obj, paginator)
    return render(request, 'pracownicy/lista.html', {
        'pracownicy': page_obj,
        'q': q,
        'arkusz_q': arkusz_q,
        'nieobecni': nieobecni,
        'show_etat': show_etat,
        'show_apt': show_apt,
        'filter_params': filter_params,
        'arkusze_tabs': arkusze_tabs,
        'page_range': pr,
        'pr_start': pr_start,
        'pr_end': pr_end,
        **col_filters,
        'has_col_filters': any(col_filters.values()),
    })


# API endpoint: zwraca kompetencje pracownika jako JSON (używane przez modal w UI)
@hr_lub_kierownik
def kompetencje_pracownika(request, pk):
    p = get_object_or_404(Pracownik, pk=pk)
    komp = (
        KompetencjaPracownika.objects
        .filter(pracownik=p)
        .select_related('aktywnosc')
        .order_by('aktywnosc__dzial', 'aktywnosc__nazwa')
    )
    return JsonResponse({
        'pracownik': f'{p.imie} {p.nazwisko}',
        'kompetencje': [
            {'dzial': k.aktywnosc.dzial, 'aktywnosc': k.aktywnosc.nazwa, 'wynik': k.wynik}
            for k in komp
        ],
    })


# Usuwa pojedynczego pracownika — tylko rola admin (patrz apps/konta/tests.py); POST-only (GET jest ignorowany)
@wymaga_roli('admin')
def usun_pracownika(request, pk):
    if request.method == 'POST':
        p = get_object_or_404(Pracownik, pk=pk)
        imie, nazwisko = p.imie, p.nazwisko
        p.delete()
        messages.success(request, f'Usunięto pracownika {imie} {nazwisko}.')
    return redirect('pracownicy:lista')


# Usuwa WSZYSTKICH pracowników z bazy — operacja destruktywna, tylko rola admin
@wymaga_roli('admin')
def usun_wszystkich(request):
    if request.method == 'POST':
        ile = Pracownik.objects.count()
        Pracownik.objects.all().delete()
        messages.success(request, f'Usunięto {ile} pracowników.')
    return redirect('pracownicy:lista')


# ── Plany dzienne ──────────────────────────────────────────────────────────────

# Lista wszystkich zaimportowanych planów dziennych z licznikami aktywności i rekordów
@hr_lub_kierownik
def plany_lista(request):
    plany = (
        PlanDzienny.objects
        .annotate(
            total_aktywnosci=Count('zapotrzebowania__aktywnosc', distinct=True),
            total_rekordow=Count('zapotrzebowania'),
        )
        # select_related('przydzial') — sprawdza czy plan ma już obliczony przydział
        .select_related('przydzial')
        # Pełny wynik przydziału jest duży, a lista pokazuje tylko jego datę. Bez defer baza
        # grupowałaby po nim każdy wiersz planu i strona zwalniałaby z każdym nowym planem
        .defer('przydzial__dane')
        .order_by('-data_importu')
    )
    return render(request, 'pracownicy/plany_lista.html', {'plany': plany})


# Usuwa plan dzienny wraz z jego przydziałem — tylko rola admin (patrz apps/konta/tests.py); POST-only
@wymaga_roli('admin')
def usun_plan(request, pk):
    if request.method == 'POST':
        plan = get_object_or_404(PlanDzienny, pk=pk)
        nazwa = plan.nazwa_pliku
        plan.delete()
        messages.success(request, f'Usunięto plan: {nazwa}.')
    return redirect('pracownicy:plany_lista')


# ── Lista pracowników APT ──────────────────────────────────────────────────────

# Lista pracowników agencyjnych z liczbą ocen i paginacją (50 na stronę)
@hr_lub_kierownik
def lista_pracownikow_apt(request):
    qs = PracownikAPT.objects.annotate(
        liczba_ocen=Count('oceny')
    ).order_by('nazwisko', 'imie')
    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page', 1))
    pr, pr_start, pr_end = _page_range(page_obj, paginator)
    return render(request, 'pracownicy/lista_pracownikow_apt.html', {
        'pracownicy_apt': page_obj,
        'page_range': pr,
        'pr_start': pr_start,
        'pr_end': pr_end,
    })
