# ==============================================================================
# DLA MANAGERA | Import pracowników etatowych
# ------------------------------------------------------------------------------
# Co robi: łączy dwa pliki Excel (umiejętności oraz struktura z nieobecnościami) w jedną
# listę pracowników. Tak jak przy planie, najpierw jest podgląd, potem zatwierdzenie.
#
# NAJWAŻNIEJSZE: zatwierdzenie zastępuje całą listę. Dotychczasowi pracownicy etatowi
# są usuwani i zapisywani od nowa z pliku, więc plik musi być kompletny.
# Ta sama osoba w obu plikach jest rozpoznawana po nazwisku i imieniu.
# ==============================================================================

"""Import pracowników etatowych (kompetencje + struktura) — upload → podgląd → confirm.

DESTRUKTYWNE: `_zapisz_pracownikow` usuwa WSZYSTKICH etatowych pracowników i tworzy
ich od nowa z importu — patrz CLAUDE.md, „Pracownik import jest destrukcyjny".
"""
import json
import uuid
from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.konta.decorators import hr_lub_kierownik
from ..models import AbsencjaPracownika, Aktywnosc, KompetencjaPracownika, Pracownik
from ..parsers.kompetencje import parsuj_kompetencje
from ..parsers.struktura import parsuj_strukture
from ..validators import waliduj_plik_importu
from .utils import _plik_podgladu, _tmp_dir


# Widok importu pracowników — obsługuje dwa pliki: kompetencje i struktura (oba opcjonalne)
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
    plik_kompetencje = request.FILES.get('plik_kompetencje')
    plik_struktura = request.FILES.get('plik_struktura')

    if not plik_kompetencje and not plik_struktura:
        messages.error(request, 'Wybierz co najmniej jeden plik.')
        return render(request, 'pracownicy/import_pracownicy.html', {
            'pracownicy_count': pracownicy_count,
            'workflow': workflow,
        })

    # Słowniki wynikowe — scalane z obu plików (ten sam pracownik w obu)
    pracownicy_dict: dict[tuple, dict] = {}
    kompetencje_dict: dict[tuple, list] = {}
    absencje_list: list[dict] = []
    ostrzezenia: list[str] = []

    if plik_kompetencje:
        try:
            waliduj_plik_importu(plik_kompetencje)
        except ValidationError as exc:
            messages.error(request, exc.message)
            return render(request, 'pracownicy/import_pracownicy.html', {
                'pracownicy_count': pracownicy_count,
                'workflow': workflow,
            })
        try:
            p_list, k_dict, ostr = parsuj_kompetencje(plik_kompetencje)
            for p in p_list:
                key = (p['nazwisko'], p['imie'])
                # Pola strukturalne (dzial, zmiana) NIE są brane z pliku kompetencji
                # bo tam bywają niekompletne — zostaną nadpisane przez plik struktury
                _tylko_struktura = {'dzial', 'zmiana', 'zmiana_grupa'}
                p_komp = {k: v for k, v in p.items() if k not in _tylko_struktura}
                pracownicy_dict[key] = {**pracownicy_dict.get(key, {}), **p_komp}
            for key, komp in k_dict.items():
                kompetencje_dict.setdefault(key, []).extend(komp)
            ostrzezenia.extend(ostr)
        except Exception as exc:
            messages.error(request, f'Błąd parsowania pliku kompetencji: {exc}')
            return render(request, 'pracownicy/import_pracownicy.html', {
                'pracownicy_count': pracownicy_count,
                'workflow': workflow,
            })

    if plik_struktura:
        try:
            waliduj_plik_importu(plik_struktura)
        except ValidationError as exc:
            messages.error(request, exc.message)
            return render(request, 'pracownicy/import_pracownicy.html', {
                'pracownicy_count': pracownicy_count,
                'workflow': workflow,
            })
        try:
            p_list, a_list, ostr = parsuj_strukture(plik_struktura)
            for p in p_list:
                key = (p['nazwisko'], p['imie'])
                # Dane struktury nadpisują kompetencje dla tych samych pracowników (merge)
                pracownicy_dict[key] = {**pracownicy_dict.get(key, {}), **p}
            absencje_list.extend(a_list)
            ostrzezenia.extend(ostr)
        except Exception as exc:
            messages.error(request, f'Błąd parsowania pliku struktury: {exc}')
            return render(request, 'pracownicy/import_pracownicy.html', {
                'pracownicy_count': pracownicy_count,
                'workflow': workflow,
            })

    if not pracownicy_dict:
        messages.error(request, 'Nie znaleziono pracowników w przesłanych plikach.')
        return render(request, 'pracownicy/import_pracownicy.html', {
            'pracownicy_count': pracownicy_count,
            'workflow': workflow,
        })

    # Scal pracowników z ich kompetencjami w jeden słownik
    pracownicy_list = [
        {**pdata, 'kompetencje': kompetencje_dict.get(key, [])}
        for key, pdata in pracownicy_dict.items()
    ]

    stats = {
        'total_pracownikow': len(pracownicy_list),
        'total_kompetencji': sum(len(p['kompetencje']) for p in pracownicy_list),
        'total_absencji': len(absencje_list),
    }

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
        'absencje': absencje_list,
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
        'ostrzezenia': ostrzezenia,
        'tmp_uuid': tmp_id,
        'plik_kompetencje_nazwa': plik_kompetencje.name if plik_kompetencje else None,
        'plik_struktura_nazwa': plik_struktura.name if plik_struktura else None,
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
    # Mapa (imie, nazwisko) → pk — do wiązania kompetencji i absencji z pracownikiem
    pk_by_name: dict[tuple, int] = {(p.imie, p.nazwisko): p.pk for p in created}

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

    # Zapisz absencje — klucz format "Nazwisko|Imie" (z parsera struktury)
    abs_objs = []
    for a in data['absencje']:
        klucz = a.get('pracownik_klucz', '')
        if '|' not in klucz:
            continue
        nazwisko, imie = klucz.split('|', 1)
        pk = pk_by_name.get((imie, nazwisko))
        if pk is None:
            continue  # pracownik z absencją nie istnieje (tylko w strukturze, nie w kompetencjach)
        try:
            d = date.fromisoformat(a['data'][:10])
        except (ValueError, KeyError):
            continue
        abs_objs.append(AbsencjaPracownika(pracownik_id=pk, data=d, typ=a['typ']))
    AbsencjaPracownika.objects.bulk_create(abs_objs, ignore_conflicts=True)
