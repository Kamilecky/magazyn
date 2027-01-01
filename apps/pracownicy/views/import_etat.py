# ==============================================================================
# DLA MANAGERA | Import pracowników etatowych
# ------------------------------------------------------------------------------
# Co robi: łączy dwa pliki Excel (umiejętności oraz struktura z nieobecnościami) w jedną
# listę pracowników. Tak jak przy planie, najpierw jest podgląd, potem zatwierdzenie.
#
# NAJWAŻNIEJSZE: zatwierdzenie zastępuje całą listę. Dotychczasowi pracownicy etatowi
# są usuwani i zapisywani od nowa z plików, dlatego oba pliki są wymagane, a podgląd
# porównuje nowe liczby z obecnymi i ostrzega o brakach.
# Jak rozpoznajemy tę samą osobę w obu plikach: patrz parsers/laczenie.py.
# ==============================================================================

"""Import pracowników etatowych (kompetencje + struktura) — upload → podgląd → confirm.

DESTRUKTYWNE: `_zapisz_pracownikow` usuwa WSZYSTKICH etatowych pracowników i tworzy
ich od nowa z importu — patrz CLAUDE.md, „Pracownik import jest destrukcyjny".
"""
import json
import uuid
from collections import Counter
from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.konta.decorators import hr_lub_kierownik
from ..models import AbsencjaPracownika, Aktywnosc, KompetencjaPracownika, Pracownik
from ..parsers.kompetencje import parsuj_kompetencje
from ..parsers.laczenie import ostrzezenia_o_imiennikach, polacz_osoby
from ..parsers.struktura import parsuj_strukture
from ..validators import waliduj_plik_importu
from .przydzial import _kod_departamentu, _znany_departament
from .utils import _plik_podgladu, _tmp_dir

# Te pola bierzemy wyłącznie z pliku struktury, bo w pliku kompetencji bywają niekompletne
_TYLKO_STRUKTURA = ('dzial', 'zmiana', 'zmiana_grupa')


# Łączy wpisy jednej osoby z obu plików. Dane ze struktury mają pierwszeństwo
def _scal_pliki(z_kompetencji: dict, ze_struktury: dict) -> dict:
    dane = {k: v for k, v in z_kompetencji.items() if k not in _TYLKO_STRUKTURA}
    return {**dane, **ze_struktury}


# Szuka oznak, że w plikach czegoś brakuje. Import można mimo to zatwierdzić, decyduje człowiek
def _ostrzezenia_o_brakach(pracownicy: list[dict], stats: dict, w_bazie: dict) -> list[str]:
    ostrzezenia = []

    for nazwa in ('pracownikow', 'kompetencji'):
        przed, po = w_bazie[nazwa], stats[f'total_{nazwa}']
        if po < przed * 0.8:
            etykieta = {'pracownikow': 'pracowników', 'kompetencji': 'kompetencji'}[nazwa]
            ostrzezenia.append(f'Liczba {etykieta} spadnie z {przed} do {po}. Sprawdź, czy pliki są kompletne.')
    if w_bazie['absencji'] and not stats['total_absencji']:
        ostrzezenia.append(f'W pliku nie ma żadnych absencji, a w bazie jest ich {w_bazie["absencji"]}. '
                           f'Po imporcie wszyscy będą uznani za obecnych.')

    # Agencje (APT) są tylko w pliku kompetencji i to jest prawidłowe
    etatowi = [p for p in pracownicy if not _kod_departamentu(p.get('departament')).startswith('APT')]
    bez_struktury = [p for p in etatowi if not p.get('_sheet')]
    bez_ocen = [p for p in etatowi if not p['kompetencje']]
    if bez_struktury:
        ostrzezenia.append(f'Brak w pliku struktury: {_kilka_osob(bez_struktury)}. '
                           f'Nie będą mieć działu, zmiany ani absencji.')
    if bez_ocen:
        ostrzezenia.append(f'Bez żadnej oceny: {_kilka_osob(bez_ocen)}.')

    nieznane = Counter(p['departament'] for p in pracownicy if not _znany_departament(p.get('departament')))
    for kod, ile in nieznane.items():
        ostrzezenia.append(f'Nieznany kod departamentu „{kod}” (osób: {ile}). '
                           f'Przydział nie dopasuje ich po departamencie.')
    return ostrzezenia


# Skraca listę nazwisk, np. „7 os. (Kowalski Jan, Nowak Ewa, …)”
def _kilka_osob(osoby: list[dict]) -> str:
    nazwiska = ', '.join(f'{p["nazwisko"]} {p["imie"]}' for p in osoby[:5])
    return f'{len(osoby)} os. ({nazwiska}{", …" if len(osoby) > 5 else ""})'


# Widok importu pracowników — wymaga dwóch plików: kompetencje i struktura
@hr_lub_kierownik
def import_pracownicy(request):
    pracownicy_count = Pracownik.objects.count()

    if request.method == 'GET':
        workflow = request.GET.get('workflow') == '1'
        return render(request, 'pracownicy/import_pracownicy.html', {
            'pracownicy_count': pracownicy_count,
            'workflow': workflow,
        })

    workflow = request.POST.get('workflow') == '1'
    action = request.POST.get('action', 'upload')

    # ETAP 2: zatwierdzenie. Dopiero tutaj stara lista jest zastępowana nową.
    # Akcja: potwierdź import — odczytaj dane z pliku tymczasowego i zapisz do DB
    if action == 'confirm':
        tmp_uuid = request.POST.get('tmp_uuid', '')
        tmp_path = _plik_podgladu(tmp_uuid)
        if tmp_path is None:
            messages.error(request, 'Sesja importu wygasła — prześlij pliki ponownie.')
            return redirect('import_danych:import_pracownicy')
        try:
            data = json.loads(tmp_path.read_text(encoding='utf-8'))
            if data.get('absencje'):
                # Dawny zapis podglądu trzymał absencje osobno. Przyjęcie go zgubiłoby je po cichu
                raise ValueError('podgląd pochodzi ze starszej wersji programu, wgraj pliki ponownie')
            _zapisz_pracownikow(data)
            s = data['stats']
            messages.success(
                request,
                f'Zaimportowano {s["total_pracownikow"]} pracowników, '
                f'{s["total_kompetencji"]} kompetencji, '
                f'{s["total_absencji"]} absencji.',
            )
        except Exception as exc:
            messages.error(request, f'Błąd zapisu do bazy danych: {exc}')
        finally:
            tmp_path.unlink(missing_ok=True)
        if workflow:
            return redirect(reverse('import_danych:import_pracownicy_apt') + '?workflow=1')
        return redirect('pracownicy:lista')

    # ETAP 1: wgranie plików i podgląd. Baza jeszcze się nie zmienia.
    # Akcja: upload — parsuj pliki i pokaż podgląd
    # Oba pliki są wymagane: zapis tworzy listę od nowa, więc brak jednego skasowałby
    # wszystkie zmiany i nieobecności albo wszystkie oceny.
    plik_kompetencje = request.FILES.get('plik_kompetencje')
    plik_struktura = request.FILES.get('plik_struktura')

    # Pokazuje błąd i formularz wgrywania. Baza zostaje bez zmian
    def blad(tresc):
        messages.error(request, tresc)
        return render(request, 'pracownicy/import_pracownicy.html', {
            'pracownicy_count': pracownicy_count,
            'workflow': workflow,
        })

    if not plik_kompetencje or not plik_struktura:
        return blad('Wybierz oba pliki: kompetencje i strukturę. Import tylko jednego z nich '
                    'skasowałby dane, które są w drugim.')

    for plik in (plik_kompetencje, plik_struktura):
        try:
            waliduj_plik_importu(plik)
        except ValidationError as exc:
            return blad(exc.message)

    try:
        z_kompetencji, ostrzezenia_k = parsuj_kompetencje(plik_kompetencje)
    except Exception as exc:
        return blad(f'Błąd parsowania pliku kompetencji: {exc}')
    try:
        ze_struktury, ostrzezenia_s = parsuj_strukture(plik_struktura)
    except Exception as exc:
        return blad(f'Błąd parsowania pliku struktury: {exc}')

    # Zły plik lub zmieniony układ kolumn daje pusty wynik. Skutek byłby taki sam jak przy braku pliku
    if not any(p['kompetencje'] for p in z_kompetencji):
        return blad('W pliku kompetencji nie znaleziono żadnych ocen. Sprawdź, czy to właściwy plik.')
    if not ze_struktury:
        return blad(' '.join(['W pliku struktury nie znaleziono pracowników.', *ostrzezenia_s]))

    pracownicy_list = polacz_osoby(z_kompetencji, ze_struktury, _scal_pliki)
    for p in pracownicy_list:
        p.setdefault('kompetencje', [])
        if 'absencje' not in p:
            # Osoba tylko z pliku kompetencji: dział i zmiana bywają tam niekompletne, więc ich nie bierzemy
            p['absencje'] = []
            for pole in _TYLKO_STRUKTURA:
                p.pop(pole, None)

    stats = {
        'total_pracownikow': len(pracownicy_list),
        'total_kompetencji': sum(len(p['kompetencje']) for p in pracownicy_list),
        'total_absencji': sum(len(p['absencje']) for p in pracownicy_list),
    }
    # Liczby sprzed importu, żeby w podglądzie było widać, co się zmieni
    w_bazie = {
        'pracownikow': pracownicy_count,
        'kompetencji': KompetencjaPracownika.objects.count(),
        'absencji': AbsencjaPracownika.objects.count(),
    }
    ostrzezenia = [
        *ostrzezenia_k, *ostrzezenia_s,
        *_ostrzezenia_o_brakach(pracownicy_list, stats, w_bazie),
        *ostrzezenia_o_imiennikach(pracownicy_list),
    ]

    # Grupowanie per arkusz do podglądu w modalu (zakładki IB/OB/FF/ZW/PR)
    _SHEET_ORDER = ['Struktura IN', 'Struktura IB', 'Struktura OB', 'Struktura FF', 'Struktura ZW', 'Struktura PR']
    _SHEET_LABEL = {
        'Struktura IN': 'IN — Inbound',
        'Struktura IB': 'IB — Inbound',
        'Struktura OB': 'OB — Outbound',
        'Struktura FF': 'FF — Fulfilment',
        'Struktura ZW': 'ZW — Zwroty',
        'Struktura PR': 'PR — Prasa',
    }
    arkusze: dict[str, list] = {}
    for p in pracownicy_list:
        # Pracownicy tylko z pliku kompetencji (bez struktury) trafiają do osobnej zakładki
        sheet = p.get('_sheet') or 'Tylko KOMPETENCJE'
        arkusze.setdefault(sheet, []).append(p)

    podglad_arkusze = []
    seen = set()
    for sh in _SHEET_ORDER:
        if sh in arkusze:
            podglad_arkusze.append({
                'key': sh.replace(' ', '_'),
                'label': _SHEET_LABEL.get(sh, sh),
                'count': len(arkusze[sh]),
                'pracownicy': arkusze[sh][:40],  # max 40 pracowników w podglądzie
            })
            seen.add(sh)
    for sh, workers in arkusze.items():
        if sh not in seen:
            podglad_arkusze.append({
                'key': sh.replace(' ', '_'),
                'label': sh,
                'count': len(workers),
                'pracownicy': workers[:40],
            })

    data = {
        'pracownicy': pracownicy_list,
        'ostrzezenia': ostrzezenia,
        'stats': stats,
    }

    tmp_id = str(uuid.uuid4())
    # default=str — obsługa dat (obiekt date nie jest serializowalny jako JSON)
    (_tmp_dir() / f'{tmp_id}.json').write_text(
        json.dumps(data, ensure_ascii=False, default=str), encoding='utf-8'
    )

    return render(request, 'pracownicy/import_pracownicy.html', {
        'podglad_arkusze': podglad_arkusze,
        'stats': stats,
        'w_bazie': w_bazie,
        'ostrzezenia': ostrzezenia,
        'tmp_uuid': tmp_id,
        'plik_kompetencje_nazwa': plik_kompetencje.name,
        'plik_struktura_nazwa': plik_struktura.name,
        'pracownicy_count': pracownicy_count,
        'workflow': workflow,
    })


# UWAGA przy zmianach: to miejsce usuwa dane. Zapis jest objęty jedną transakcją
# (@transaction.atomic): przy błędzie wszystko wraca do stanu sprzed importu.
# Zapisuje pracowników do DB — DESTRUKTYWNE: usuwa wszystkich i tworzy od nowa
@transaction.atomic
def _zapisz_pracownikow(data: dict) -> None:
    # Usuń wszystkich istniejących pracowników (cascade usuwa kompetencje i absencje)
    Pracownik.objects.all().delete()

    nowi = []
    for p in data['pracownicy']:
        dt = p.get('data_zatrudnienia')
        if isinstance(dt, str) and dt:
            try:
                dt = date.fromisoformat(dt[:10])
            except ValueError:
                dt = None
        elif not isinstance(dt, date):
            dt = None

        zmiana     = p.get('zmiana', '').strip().upper()
        zmiana_gr  = p.get('zmiana_grupa', '').strip()
        # Normalizacja: jeśli zmiana_grupa to sama cyfra (np. "2") a zmiana to litera (np. "C")
        # → scalamy do formatu "C-2" używanego przez algorytm przydziału
        if zmiana and zmiana_gr and zmiana_gr.isdigit():
            zmiana_gr = f'{zmiana}-{zmiana_gr}'

        nowi.append(Pracownik(
            nr_ewidencyjny=p.get('nr_ewidencyjny') or None,
            imie=p.get('imie', ''),
            nazwisko=p.get('nazwisko', ''),
            departament=p.get('departament', ''),
            stanowisko=p.get('stanowisko', ''),
            strefa=p.get('strefa', ''),
            dzial=p.get('dzial', ''),
            zmiana=zmiana,
            zmiana_grupa=zmiana_gr,
            przelozony=p.get('przelozony', ''),
            komentarz=p.get('komentarz', ''),
            data_zatrudnienia=dt,
            arkusz=p.get('_sheet', ''),
        ))

    # bulk_create zwraca listę z przypisanymi PKami — potrzebne do przypisania kompetencji
    created = Pracownik.objects.bulk_create(nowi)
    # Oceny i absencje wiążemy po kolejności na liście, nie po nazwisku, bo imiennicy to różne osoby

    # Zapisz kompetencje dla każdego pracownika
    aktywnosci_cache: dict[tuple, int] = {}
    komp_objs = []
    for prac_data, prac_obj in zip(data['pracownicy'], created):
        for k in prac_data.get('kompetencje', []):
            key = (k['aktywnosc_nazwa'], k['aktywnosc_dzial'])
            if key not in aktywnosci_cache:
                akt, _ = Aktywnosc.objects.get_or_create(
                    nazwa=k['aktywnosc_nazwa'], dzial=k['aktywnosc_dzial']
                )
                aktywnosci_cache[key] = akt.pk
            komp_objs.append(KompetencjaPracownika(
                pracownik_id=prac_obj.pk,
                aktywnosc_id=aktywnosci_cache[key],
                wynik=k['wynik'],
            ))
    KompetencjaPracownika.objects.bulk_create(komp_objs, ignore_conflicts=True)

    # Zapisz absencje
    abs_objs = []
    for prac_data, prac_obj in zip(data['pracownicy'], created):
        for a in prac_data.get('absencje', []):
            try:
                d = date.fromisoformat(a['data'][:10])
            except (ValueError, KeyError):
                continue
            abs_objs.append(AbsencjaPracownika(pracownik_id=prac_obj.pk, data=d, typ=a['typ']))
    AbsencjaPracownika.objects.bulk_create(abs_objs, ignore_conflicts=True)
