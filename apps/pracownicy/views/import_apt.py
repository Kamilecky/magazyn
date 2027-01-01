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
from collections import defaultdict

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.konta.decorators import hr_lub_kierownik
from ..models import KolumnaAPT, OcenaAPT, PracownikAPT
from ..parsers.laczenie import klucz_osoby, ostrzezenia_o_imiennikach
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

    # Kontrola pliku (rozszerzenie i rozmiar), zanim cokolwiek z niego czytamy
    try:
        waliduj_plik_importu(plik)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    # Odczyt Excela. Błąd układu pliku kończy się komunikatem, a nie awarią strony
    try:
        pracownicy_apt, ostrzezenia = parsuj_pracownikow_apt(plik)
    except Exception as exc:
        messages.error(request, f'Błąd parsowania pliku: {exc}')
        return render(request, 'pracownicy/import_pracownicy_apt.html', base_ctx)

    # Dołóż ostrzeżenia o osobach z tym samym imieniem i nazwiskiem
    ostrzezenia = ostrzezenia + ostrzezenia_o_imiennikach(pracownicy_apt)
    stats = {'total_pracownikow': len(pracownicy_apt)}
    data = {'pracownicy_apt': pracownicy_apt, 'ostrzezenia': ostrzezenia, 'stats': stats}

    # Zapisz odczytane dane na boku. Do bazy trafią dopiero po kliknięciu „Zatwierdź”
    tmp_id = str(uuid.uuid4())
    (_tmp_dir() / f'{tmp_id}.json').write_text(
        json.dumps(data, ensure_ascii=False, default=str), encoding='utf-8'
    )

    # Na ekranie pokazujemy 20 pierwszych osób, ale zatwierdzenie zapisze wszystkie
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
    # Obecne osoby pogrupowane po (nazwisko, imię). Lista, bo imienników może być kilku
    obecni: dict[tuple, list[PracownikAPT]] = defaultdict(list)
    for obj in PracownikAPT.objects.order_by('pk'):
        obecni[(obj.nazwisko, obj.imie)].append(obj)

    # Dla każdego wiersza z pliku znajdź tę samą osobę w bazie, a gdy jej nie ma, utwórz nową.
    # Wśród imienników najpierw liczy się ta sama agencja, potem ta sama grupa.
    # Najpierw rozdzielamy wiersze zgodne co do agencji i grupy, żeby nikt nie zabrał cudzego rekordu
    wiersze = data['pracownicy_apt']
    dopasowani: dict[int, PracownikAPT] = {}
    for pola in (('nazwa_agencji', 'grupa'), ('nazwa_agencji',), ()):
        for i, p in enumerate(wiersze):
            if i in dopasowani:
                continue
            kandydaci = obecni[klucz_osoby(p)]
            for obj in kandydaci:
                if all(getattr(obj, pole) == p.get(pole, '') for pole in pola):
                    dopasowani[i] = obj
                    kandydaci.remove(obj)
                    break

    # Usuń pracowników, którzy nie wystąpili w nowym pliku (nikt ich nie dopasował)
    do_usuniecia = [obj.pk for reszta in obecni.values() for obj in reszta]
    PracownikAPT.objects.filter(pk__in=do_usuniecia).delete()

    # Zaktualizuj istniejących (agencja, płeć, grupa) i utwórz nowych
    nowi = []
    osoby = []  # obiekt bazy dla każdego wiersza pliku, w tej samej kolejności
    for i, p in enumerate(wiersze):
        obj = dopasowani.get(i)
        if obj is None:
            obj = PracownikAPT(nazwisko=p.get('nazwisko', ''), imie=p.get('imie', ''))
            nowi.append(obj)
        obj.nazwa_agencji = p.get('nazwa_agencji', '')
        obj.plec = p.get('plec', '')
        obj.grupa = p.get('grupa', '')
        osoby.append(obj)
    PracownikAPT.objects.bulk_update(dopasowani.values(), ['nazwa_agencji', 'plec', 'grupa'])
    PracownikAPT.objects.bulk_create(nowi)

    # Odśwież oceny: usuń stare i wstaw wszystkie od nowa
    OcenaAPT.objects.filter(pracownik_apt__in=dopasowani.values()).delete()
    OcenaAPT.objects.bulk_create([
        OcenaAPT(
            pracownik_apt=obj,
            numer_kolumny=int(numer_str),
            ocena=float(ocena) if ocena is not None else None,
        )
        for obj, p in zip(osoby, wiersze)
        for numer_str, ocena in p.get('oceny', {}).items()
    ], ignore_conflicts=True)

    return {'utworzono': len(nowi), 'zaktualizowano': len(dopasowani), 'usunieto': len(do_usuniecia)}
