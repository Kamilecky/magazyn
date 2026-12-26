# ==============================================================================
# DLA MANAGERA | Import pracowników agencyjnych (APT)
# ------------------------------------------------------------------------------
# Co robi: aktualizuje listę pracowników agencji na podstawie pliku Excel.
# Różnica względem etatowych: tu porównujemy listy. Nowe osoby dodajemy, obecne
# aktualizujemy, a usuwamy tylko te, których nie ma już w pliku.
# Na tym ekranie ustala się też, jaki dział oznacza każda z kolumn 1-14.
# ==============================================================================

"""Import pracowników APT (agencyjnych) — mapowanie kolumn, upload → podgląd → confirm (sync)."""
import json
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.konta.decorators import hr_lub_kierownik
from ..models import KolumnaAPT, OcenaAPT, PracownikAPT
from ..parsers.pracownicy_apt import parsuj_pracownikow_apt
from ..validators import waliduj_plik_importu
from .utils import _plik_podgladu, _tmp_dir


# Widok importu APT — obsługuje trzy akcje: upload, confirm, save_mapping (konfiguracja kolumn)
@hr_lub_kierownik
def import_pracownicy_apt(request):
    # Aktualne mapowanie kolumn (1–14) → nazwy działów
    kolumny = {k.numer_kolumny: k.nazwa_dzialu for k in KolumnaAPT.objects.all()}
    apt_count = PracownikAPT.objects.count()

    if request.method == 'GET':
        workflow = request.GET.get('workflow') == '1'
        base_ctx = {'kolumny': kolumny, 'numery_kolumn': range(1, 15), 'apt_count': apt_count, 'workflow': workflow}
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    workflow = request.POST.get('workflow') == '1'
    base_ctx = {'kolumny': kolumny, 'numery_kolumn': range(1, 15), 'apt_count': apt_count, 'workflow': workflow}
    action = request.POST.get('action', 'upload')

    # Akcja: zapisz mapowanie kolumn (admin przypisuje kolumny do działów)
    if action == 'save_mapping':
        nowe = []
        for i in range(1, 15):
            nazwa = request.POST.get(f'kolumna_{i}', '').strip()
            if nazwa:
                nowe.append(KolumnaAPT(numer_kolumny=i, nazwa_dzialu=nazwa))
        with transaction.atomic():  # albo cała podmiana, albo nic
            KolumnaAPT.objects.all().delete()
            KolumnaAPT.objects.bulk_create(nowe)
        messages.success(request, f'Zapisano mapowanie {len(nowe)} kolumn APT.')
        kolumny = {k.numer_kolumny: k.nazwa_dzialu for k in KolumnaAPT.objects.all()}
        return render(request, 'pracownicy/import_pracownicy_apt.html', {
            'kolumny': kolumny,
            'numery_kolumn': range(1, 15),
            'apt_count': apt_count,
            'workflow': workflow,
        })

    # ETAP 2: zatwierdzenie, czyli zapis zmian do bazy.
    # Akcja: potwierdź import (synchronizacja APT: dodaj nowych, zaktualizuj istniejących, usuń usuniętych)
    if action == 'confirm':
        tmp_uuid = request.POST.get('tmp_uuid', '')
        tmp_path = _plik_podgladu(tmp_uuid)
        if tmp_path is None:
            messages.error(request, 'Sesja importu wygasła — prześlij plik ponownie.')
            return redirect('import_danych:import_pracownicy_apt')
        try:
            data = json.loads(tmp_path.read_text(encoding='utf-8'))
            counts = _zapisz_pracownikow_apt(data)
            messages.success(
                request,
                f'APT zaktualizowane: '
                f'{counts["utworzono"]} nowych, '
                f'{counts["zaktualizowano"]} zaktualizowanych, '
                f'{counts["usunieto"]} usuniętych.',
            )
        except Exception as exc:
            messages.error(request, f'Błąd zapisu: {exc}')
        finally:
            tmp_path.unlink(missing_ok=True)
        if workflow:
            return redirect(reverse('pracownicy:macierz_procesowa') + '?workflow=1')
        return redirect('import_danych:import_pracownicy_apt')

    # ETAP 1: wgranie pliku i podgląd. Baza jeszcze się nie zmienia.
    # Akcja: upload — parsuj plik i pokaż podgląd pierwszych 20 pracowników
    plik = request.FILES.get('plik')
    if not plik:
        messages.error(request, 'Nie wybrano pliku.')
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    try:
        waliduj_plik_importu(plik)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    try:
        pracownicy_apt, ostrzezenia = parsuj_pracownikow_apt(plik)
    except Exception as exc:
        messages.error(request, f'Błąd parsowania pliku: {exc}')
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    stats = {'total_pracownikow': len(pracownicy_apt)}
    data = {'pracownicy_apt': pracownicy_apt, 'ostrzezenia': ostrzezenia, 'stats': stats}

    tmp_id = str(uuid.uuid4())
    (_tmp_dir() / f'{tmp_id}.json').write_text(
        json.dumps(data, ensure_ascii=False, default=str), encoding='utf-8'
    )

    return render(request, 'pracownicy/import_pracownicy_apt.html', {
        **base_ctx,
        'podglad': pracownicy_apt[:20],
        'stats': stats,
        'ostrzezenia': ostrzezenia,
        'tmp_uuid': tmp_id,
        'nazwa_pliku': plik.name,
    })


# Synchronizuje pracowników APT: dodaje nowych, aktualizuje istniejących, usuwa usuniętych
@transaction.atomic
def _zapisz_pracownikow_apt(data: dict) -> dict:
    """Sync APT workers: update existing, create new, delete removed. Returns counts."""
    incoming = data['pracownicy_apt']
    # Mapa (nazwisko, imie) → dane z importu
    incoming_map: dict[tuple, dict] = {
        (p.get('nazwisko', ''), p.get('imie', '')): p for p in incoming
    }

    # Mapa (nazwisko, imie) → obiekt DB — do porównania co dodać/zaktualizować/usunąć
    existing_map: dict[tuple, 'PracownikAPT'] = {
        (p.nazwisko, p.imie): p for p in PracownikAPT.objects.all()
    }

    # Usuń pracowników którzy nie wystąpili w nowym pliku
    to_delete_pks = [obj.pk for key, obj in existing_map.items() if key not in incoming_map]
    if to_delete_pks:
        PracownikAPT.objects.filter(pk__in=to_delete_pks).delete()

    # Zaktualizuj istniejących pracowników (agencja, płeć, grupa)
    to_update: list['PracownikAPT'] = []
    for key, obj in existing_map.items():
        if key not in incoming_map:
            continue
        pdata = incoming_map[key]
        obj.nazwa_agencji = pdata.get('nazwa_agencji', '')
        obj.plec = pdata.get('plec', '')
        obj.grupa = pdata.get('grupa', '')
        to_update.append(obj)
    if to_update:
        PracownikAPT.objects.bulk_update(to_update, ['nazwa_agencji', 'plec', 'grupa'])

    # Utwórz nowych pracowników
    new_keys = [key for key in incoming_map if key not in existing_map]
    created = PracownikAPT.objects.bulk_create([
        PracownikAPT(
            nazwisko=key[0],
            imie=key[1],
            nazwa_agencji=incoming_map[key].get('nazwa_agencji', ''),
            plec=incoming_map[key].get('plec', ''),
            grupa=incoming_map[key].get('grupa', ''),
        )
        for key in new_keys
    ])

    # Odśwież oceny: usuń stare dla zaktualizowanych, wstaw wszystkie od nowa
    updated_pks = [obj.pk for obj in to_update]
    if updated_pks:
        OcenaAPT.objects.filter(pracownik_apt_id__in=updated_pks).delete()

    oceny_objs = []
    # Oceny dla zaktualizowanych pracowników
    for obj in to_update:
        for numer_str, ocena in incoming_map[(obj.nazwisko, obj.imie)].get('oceny', {}).items():
            oceny_objs.append(OcenaAPT(
                pracownik_apt=obj,
                numer_kolumny=int(numer_str),
                ocena=float(ocena) if ocena is not None else None,
            ))
    # Oceny dla nowo utworzonych pracowników
    for obj, key in zip(created, new_keys):
        for numer_str, ocena in incoming_map[key].get('oceny', {}).items():
            oceny_objs.append(OcenaAPT(
                pracownik_apt=obj,
                numer_kolumny=int(numer_str),
                ocena=float(ocena) if ocena is not None else None,
            ))
    OcenaAPT.objects.bulk_create(oceny_objs, ignore_conflicts=True)

    return {'utworzono': len(created), 'zaktualizowano': len(to_update), 'usunieto': len(to_delete_pks)}
