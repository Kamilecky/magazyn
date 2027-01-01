# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 4 z 9: jak wczytujemy Excela
# ------------------------------------------------------------------------------
# Co robi: wczytuje plan pracy na dany dzień. Pozostałe importy działają podobnie.
#
# Import ma dwa etapy, żeby błędny plik nie trafił od razu do bazy:
#     1. WGRANIE       kontrola pliku -> odczyt -> podgląd na ekranie
#                      (w bazie jeszcze nic się nie zmienia)
#     2. ZATWIERDZENIE użytkownik klika „Importuj” i dopiero wtedy zapisujemy dane
# Pomiędzy etapami odczytane dane czekają w pliku tymczasowym (katalog tmp/).
#
# Ekran zapisuje też, która brygada (A/B/C) pracuje na której zmianie.
# ==============================================================================

"""Import planu zmianowego (Excel) — upload → podgląd → confirm."""
import json
import uuid
from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.konta.decorators import hr_lub_kierownik
from ..models import Aktywnosc, KonfiguracjaZmian, PlanDzienny, ZapotrzebowanieGodzinowe
from ..parsers.plan_dzienny import parsuj_plan_dzienny
from ..validators import waliduj_plik_importu
from .utils import _plik_podgladu, _tmp_dir


# Widok importu planu zmianowego — obsługuje trzy akcje: upload, confirm, save_config
@hr_lub_kierownik
def import_plan_zmianowy(request):
    plany_count = PlanDzienny.objects.count()

    # GET — wyświetl formularz z aktualną konfiguracją zmian
    if request.method == 'GET':
        return render(request, 'pracownicy/import_plan_zmianowy.html', {
            'plany_count': plany_count,
            'konfig_zmian': KonfiguracjaZmian.pobierz(),
            'workflow': request.GET.get('workflow') == '1',
        })

    workflow = request.POST.get('workflow') == '1'
    action = request.POST.get('action', 'upload')

    # Akcja: zapisz konfigurację liter zmian (I=A/B/C, II=A/B/C, III=A/B/C)
    if action == 'save_config':
        cfg = KonfiguracjaZmian.pobierz()
        z1 = request.POST.get('zmiana_1', 'A')
        z2 = request.POST.get('zmiana_2', 'B')
        z3 = request.POST.get('zmiana_3', 'C')
        valid = {'A', 'B', 'C'}
        # Każda litera musi być użyta dokładnie raz (bez duplikatów)
        if z1 in valid and z2 in valid and z3 in valid and len({z1, z2, z3}) == 3:
            cfg.zmiana_1, cfg.zmiana_2, cfg.zmiana_3 = z1, z2, z3
            cfg.save()
            messages.success(request, f'Konfiguracja zmian zapisana: I={z1}, II={z2}, III={z3}.')
        else:
            messages.error(request, 'Nieprawidłowa konfiguracja — każda litera (A/B/C) musi być użyta dokładnie raz.')
        url = reverse('import_danych:import_plan_zmianowy')
        return redirect(f'{url}?workflow=1' if workflow else url)

    # ETAP 2: użytkownik obejrzał podgląd i zatwierdził, więc zapisujemy dane do bazy.
    # Akcja: potwierdź import (użytkownik kliknął "Importuj" po podglądzie)
    if action == 'confirm':
        tmp_uuid = request.POST.get('tmp_uuid', '')
        tmp_path = _plik_podgladu(tmp_uuid)
        retry_url = reverse('import_danych:import_plan_zmianowy')
        if workflow:
            retry_url += '?workflow=1'
        # Plik tymczasowy może wygasnąć jeśli użytkownik odczekał zbyt długo
        if tmp_path is None:
            messages.error(request, 'Sesja importu wygasła — prześlij plik ponownie.')
            return redirect(retry_url)
        try:
            data = json.loads(tmp_path.read_text(encoding='utf-8'))
            _zapisz_plan_dzienny(data, request.user)
        except Exception as exc:
            messages.error(request, f'Błąd zapisu do bazy danych: {exc}')
            return redirect(retry_url)
        finally:
            # Zawsze usuń plik tymczasowy, nawet przy błędzie
            tmp_path.unlink(missing_ok=True)

        s = data['stats']
        messages.success(
            request,
            f'Zaimportowano plan „{s["nazwa_pliku"]}": '
            f'{s["total_aktywnosci"]} aktywności, '
            f'{s["total_rekordow"]} rekordów godzinowych.',
        )
        if workflow:
            messages.success(request, 'Workflow dodawania danych zakończony.')
        return redirect('pracownicy:plany_lista')

    # ETAP 1: użytkownik wgrał plik. Sprawdzamy go i pokazujemy podgląd, bez zapisu do bazy.
    # Akcja: upload — parsuj plik i pokaż podgląd do potwierdzenia
    data_planu_raw = request.POST.get('data_planu', '').strip()
    plik = request.FILES.get('plik')
    if not plik:
        messages.error(request, 'Nie wybrano pliku.')
        return render(request, 'pracownicy/import_plan_zmianowy.html', {
            'plany_count': plany_count,
            'konfig_zmian': KonfiguracjaZmian.pobierz(),
            'workflow': workflow,
        })

    # Kontrola pliku (rozszerzenie i rozmiar), zanim cokolwiek z niego czytamy
    try:
        waliduj_plik_importu(plik)
    except ValidationError as exc:
        messages.error(request, exc.message)
        return render(request, 'pracownicy/import_plan_zmianowy.html', {
            'plany_count': plany_count,
            'konfig_zmian': KonfiguracjaZmian.pobierz(),
            'workflow': workflow,
        })

    # Odczyt Excela. Błąd układu pliku kończy się komunikatem, a nie awarią strony
    try:
        wiersze, ostrzezenia = parsuj_plan_dzienny(plik)
    except Exception as exc:
        messages.error(request, f'Błąd parsowania pliku: {exc}')
        return render(request, 'pracownicy/import_plan_zmianowy.html', {
            'plany_count': plany_count,
            'konfig_zmian': KonfiguracjaZmian.pobierz(),
            'workflow': workflow,
        })

    # Plik poprawny, ale bez czynności: zwykle inny arkusz niż „PLAN NEW”
    if not wiersze:
        messages.error(request, 'Nie znaleziono danych aktywności w pliku. Sprawdź czy arkusz nosi nazwę „PLAN NEW".')
        return render(request, 'pracownicy/import_plan_zmianowy.html', {
            'plany_count': plany_count,
            'konfig_zmian': KonfiguracjaZmian.pobierz(),
            'workflow': workflow,
        })

    # Zlicz aktywności per dział do statystyk podglądu
    dzialy: dict[str, int] = {}
    for w in wiersze:
        dzialy[w.dzial] = dzialy.get(w.dzial, 0) + 1

    stats = {
        'nazwa_pliku': plik.name,
        'total_aktywnosci': len(wiersze),
        'total_rekordow': len(wiersze) * 24,  # 24 rekordy godzinowe per aktywność
        'dzialy': dzialy,
    }

    # Serializuj dane do JSON — przechowaj tymczasowo w pliku (pomiędzy upload a confirm)
    data = {
        'wiersze': [
            {
                'dzial': w.dzial,
                'aktywnosc': w.aktywnosc,
                'wolumen_I': w.wolumen_I,
                'wolumen_II': w.wolumen_II,
                'wolumen_III': w.wolumen_III,
                'godziny': {
                    str(zm): {str(h): v for h, v in godziny.items()}
                    for zm, godziny in w.godziny.items()
                },
            }
            for w in wiersze
        ],
        'ostrzezenia': ostrzezenia,
        'stats': stats,
        'data_planu': data_planu_raw,
    }

    # UUID jako nazwa pliku tymczasowego — zapobiega kolizjom przy jednoczesnych importach
    tmp_id = str(uuid.uuid4())
    (_tmp_dir() / f'{tmp_id}.json').write_text(
        json.dumps(data, ensure_ascii=False), encoding='utf-8'
    )

    # Pokaż podgląd pierwszych 40 wierszy do zatwierdzenia przez użytkownika
    return render(request, 'pracownicy/import_plan_zmianowy.html', {
        'podglad': wiersze[:40],
        'stats': stats,
        'ostrzezenia': ostrzezenia,
        'tmp_uuid': tmp_id,
        'nazwa_pliku': plik.name,
        'data_planu': data_planu_raw,
        'plany_count': plany_count,
        'workflow': workflow,
    })


# Zapisuje plan dzienny do DB z rekordami ZapotrzebowanieGodzinowe
@transaction.atomic
def _zapisz_plan_dzienny(data: dict, user) -> None:
    raw = data.get('data_planu', '')
    try:
        dp = date.fromisoformat(raw) if raw else None
    except ValueError:
        dp = None
    # Tworzy nowy rekord PlanDzienny (nagłówek)
    plan = PlanDzienny.objects.create(
        nazwa_pliku=data['stats']['nazwa_pliku'],
        data_planu=dp,
        importowany_przez=user,
    )
    # Cache aktywności — unika wielokrotnych get_or_create dla tej samej pary (nazwa, dział)
    aktywnosci_cache: dict[tuple, int] = {}
    rekordy = []

    for wpis in data['wiersze']:
        key = (wpis['aktywnosc'], wpis['dzial'])
        if key not in aktywnosci_cache:
            # get_or_create — nie duplikuje aktywności jeśli już istnieje z poprzedniego importu
            akt, _ = Aktywnosc.objects.get_or_create(nazwa=wpis['aktywnosc'], dzial=wpis['dzial'])
            aktywnosci_cache[key] = akt.pk

        akt_pk = aktywnosci_cache[key]
        wolumeny = {1: wpis['wolumen_I'], 2: wpis['wolumen_II'], 3: wpis['wolumen_III']}

        # Utwórz 24 rekordy godzinowe per aktywność (3 zmiany × 8 godzin)
        for zmiana_str, godziny in wpis['godziny'].items():
            zmiana = int(zmiana_str)
            for godzina_str, liczba in godziny.items():
                rekordy.append(ZapotrzebowanieGodzinowe(
                    plan=plan,
                    aktywnosc_id=akt_pk,
                    zmiana=zmiana,
                    godzina=int(godzina_str),
                    liczba_osob=float(liczba),
                    wolumen=wolumeny.get(zmiana),
                ))

    # bulk_create dla wydajności — jeden INSERT zamiast setek osobnych
    ZapotrzebowanieGodzinowe.objects.bulk_create(rekordy, ignore_conflicts=True)
