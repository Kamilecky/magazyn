# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 9 z 9: skąd wiemy, że przydział działa
# ------------------------------------------------------------------------------
# Co robi: automatycznie sprawdza zasady przydziału na małych, wymyślonych przykładach.
# Po co: po każdej zmianie w kodzie jednym poleceniem widać, czy coś się nie zepsuło:
#     python manage.py test
# Jak czytać: nazwa testu opisuje regułę, a linie self.assert... mówią, jaki wynik jest
# poprawny. Testy działają na osobnej, tymczasowej bazie, nie na prawdziwych danych.
# Zakres: testy obejmują przydział i uprawnienia, a import z Excela sprawdza tests_import.py.
# ==============================================================================

from django.test import TestCase

from .models import (
    Aktywnosc,
    KompetencjaPracownika,
    KonfiguracjaZmian,
    PlanDzienny,
    Pracownik,
    PracownikAPT,
    PrzydzialDzienny,
    ZapotrzebowanieGodzinowe,
)
from .przydzial_flow import (
    apt_pasuje_zmiana,
    dzialy_fuzzy_match,
    koszt_dopasowania,
    pasuje_zmiana,
)
from .views import _wykonaj_przydzial


# ── Testy jednostkowe (bez bazy) — semantyka P1/P2/P3 ─────────────────────────

# P1: czy osoba pracuje na danej zmianie
class PasujeZmianaTestCase(TestCase):
    # Osoba ze zmiany A pasuje do A, a nie pasuje do B
    def test_dokladne_dopasowanie_pola_zmiana(self):
        p = Pracownik(zmiana='A', zmiana_grupa='')
        self.assertTrue(pasuje_zmiana(p, 'A'))
        self.assertFalse(pasuje_zmiana(p, 'B'))

    # Gdy pole „zmiana” jest puste, liczy się pierwsza litera grupy, np. „A-1” → A
    def test_fallback_na_pierwsza_litere_zmiana_grupa(self):
        p = Pracownik(zmiana='', zmiana_grupa='A-1')
        self.assertTrue(pasuje_zmiana(p, 'A'))
        self.assertFalse(pasuje_zmiana(p, 'B'))

    # Bez zmiany i bez grupy osoba nie pasuje do żadnej litery
    def test_pracownik_bez_zmiany_nie_pasuje_do_zadnej_litery(self):
        p = Pracownik(zmiana='', zmiana_grupa='')
        self.assertFalse(pasuje_zmiana(p, 'A'))
        self.assertFalse(pasuje_zmiana(p, 'D'))

    # Pracownicy agencyjni mają tylko grupę, więc zmianę odczytujemy z niej
    def test_apt_pasuje_zmiana(self):
        apt = PracownikAPT(grupa='B-2')
        self.assertTrue(apt_pasuje_zmiana(apt, 'B'))
        self.assertFalse(apt_pasuje_zmiana(apt, 'A'))
        self.assertFalse(apt_pasuje_zmiana(PracownikAPT(grupa=''), 'A'))


# P2: porównywanie nazw działów, które w plikach bywają zapisane różnie
class DzialyFuzzyMatchTestCase(TestCase):
    # Jedna nazwa zawiera się w drugiej → ten sam dział
    def test_substring_dopasowanie(self):
        matched, ratio, metoda = dzialy_fuzzy_match('Outbound', 'Dział Outbound')
        self.assertTrue(matched)
        self.assertEqual(metoda, 'substring')

    # Drobna różnica w pisowni (podobieństwo od 0,85) → ten sam dział
    def test_fuzzy_powyzej_progu_akceptacji(self):
        matched, ratio, metoda = dzialy_fuzzy_match('Kompletacja Retail', 'Kompletacje Retail')
        self.assertTrue(matched)
        self.assertEqual(metoda, 'fuzzy')
        self.assertGreaterEqual(ratio, 0.85)

    # Podobieństwo od 0,70 do 0,85 jest niepewne: system nie łączy działów,
    # ale zapisuje ostrzeżenie, żeby sprawdził je człowiek
    def test_strefa_niepewnosci_loguje_ostrzezenie_i_nie_dopasowuje(self):
        with self.assertLogs('apps.pracownicy.przydzial_flow', level='WARNING') as logi:
            matched, ratio, metoda = dzialy_fuzzy_match('Dzial Kompletacji', 'kompletacja')
        self.assertFalse(matched)
        self.assertEqual(metoda, 'review')
        self.assertTrue(0.70 <= ratio < 0.85)
        self.assertTrue(any('przeglądu ręcznego' in msg for msg in logi.output))

    # Zupełnie różne nazwy → różne działy, bez ostrzeżenia
    def test_calkowicie_rozne_dzialy_nie_dopasowane_bez_ostrzezenia(self):
        matched, ratio, metoda = dzialy_fuzzy_match('Inbound', 'Prasa KDR')
        self.assertFalse(matched)
        self.assertEqual(metoda, 'none')


# Koszt to „punkty karne” za parę osoba–czynność. Im niższy, tym lepsze dopasowanie
class KosztDopasowaniaTestCase(TestCase):
    # Brak oceny nie przerywa programu, tylko daje najwyższą karę za kompetencje
    def test_brak_kompetencji_nie_wywala_wyjatku_i_stosuje_domyslna_kare(self):
        koszt = koszt_dopasowania('Outbound', 'Outbound', None, {}, dept_kod_ok=False)
        self.assertTrue(koszt.brak_danych)
        self.assertEqual(koszt.kompetencja, 0.0)
        self.assertEqual(koszt.koszt, 10 + 1)  # KOSZT_MAX_KOMPETENCJI + BRAK_KOMPETENCJI_PENALTY

    # Zły dział kosztuje co najmniej 10 000 punktów więcej
    def test_niezgodny_dzial_dodaje_kare_penalty_dzial(self):
        zgodny = koszt_dopasowania('Outbound', 'Outbound', 50.0, {}, dept_kod_ok=False)
        niezgodny = koszt_dopasowania('Inbound', 'Outbound', 50.0, {}, dept_kod_ok=False)
        self.assertTrue(zgodny.dzial_ok)
        self.assertFalse(niezgodny.dzial_ok)
        self.assertGreaterEqual(niezgodny.koszt - zgodny.koszt, 10_000)

    # Dział jest zawsze ważniejszy niż ocena
    def test_dominacja_penalty_dzial_nad_calym_zakresem_kompetencji(self):
        # żadna kombinacja ocen kompetencji (0-50) nie może przebić niezgodności działu
        koszty_zgodne = [
            koszt_dopasowania('Outbound', 'Outbound', w, {}, dept_kod_ok=False).koszt
            for w in range(0, 51, 5)
        ]
        koszty_niezgodne = [
            koszt_dopasowania('Inbound', 'Outbound', w, {}, dept_kod_ok=False).koszt
            for w in range(0, 51, 5)
        ]
        self.assertLess(max(koszty_zgodne), min(koszty_niezgodne))

    # Zgodność działu można też potwierdzić z góry (dept_kod_ok), bez porównywania nazw
    def test_dept_kod_ok_wymusza_zgodnosc_dzialu_dla_apt(self):
        koszt = koszt_dopasowania('', '', 30.0, {}, dept_kod_ok=True)
        self.assertTrue(koszt.dzial_ok)


# ── Testy integracyjne — pełny przebieg _wykonaj_przydzial ────────────────────

# Cały przydział od planu do wyniku, na kilku wymyślonych osobach
class WykonajPrzydzialTestCase(TestCase):
    """Nazwa aktywności musi być realnym wpisem z grupy_procesowe.GRUPY_PROCESOWE,
    żeby worker_group_score (macierz procesowa, oś niezależna od P1/P2) faktycznie
    wyliczyło ocenę z KompetencjaPracownika zamiast zawsze zwracać None."""

    AKTYWNOSC_Z_GRUPY = 'RETAIL Przyjęcia kwarantanna'  # grupa nr 1, jedyna czynność w grupie

    # Przygotowanie przed każdym testem: domyślne zmiany, pusty plan i jedna czynność
    def setUp(self):
        KonfiguracjaZmian.pobierz()  # singleton domyślny: 1->A, 2->B, 3->C, 4->D
        self.plan = PlanDzienny.objects.create(nazwa_pliku='test.xlsx')
        self.akt = Aktywnosc.objects.create(nazwa=self.AKTYWNOSC_Z_GRUPY, dzial='Outbound')

    # Dopisuje do planu: na tej zmianie o tej godzinie potrzeba tylu osób
    def _zapotrzebowanie(self, akt, zmiana, liczba_osob, godzina=8):
        ZapotrzebowanieGodzinowe.objects.create(
            plan=self.plan, aktywnosc=akt, zmiana=zmiana, godzina=godzina, liczba_osob=liczba_osob,
        )

    # Nikt nie znika z wyniku: osoby bez znanej zmiany są w sekcji „0” z powodem
    def test_osoby_bez_znanej_zmiany_sa_widoczne(self):
        def osoba(nazwisko, zmiana):
            return Pracownik.objects.create(
                imie='X', nazwisko=nazwisko, dzial='Outbound', departament='ZZ', zmiana=zmiana)
        def agencyjna(nazwisko, grupa):
            return PracownikAPT.objects.create(imie='X', nazwisko=nazwisko, grupa=grupa)
        osoba('Przydzielona', 'A')
        nieznana = osoba('Nieznana', 'E')
        pusta = agencyjna('Pusta', '')
        zla = agencyjna('Zla', 'X-1')
        brygada_d = agencyjna('BrygadaD', 'D-1')
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)

        sekcja = _wykonaj_przydzial(self.plan)['0']['__fillers__']
        powody = {(w['apt'], w['pk']): w['powod'] for w in sekcja['pracownicy']}
        self.assertEqual(powody, {
            (False, nieznana.pk): 'no_shift', (True, pusta.pk): 'no_shift',
            (True, zla.pk): 'no_shift', (True, brygada_d.pk): 'no_match',
        })
        self.assertEqual(sekcja['powody'], {'nieobecny': 0, 'capacity': 0, 'no_match': 1, 'no_shift': 3})
        self.assertEqual(sekcja['wymagana'], 4)

    # Osoba z agencji bez grupy, która dostała wolne miejsce, nie jest pokazana drugi raz
    def test_apt_bez_grupy_z_miejscem_nie_jest_nieprzydzielony(self):
        apt = PracownikAPT.objects.create(imie='X', nazwisko='Pusta', grupa='')
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)
        dane = _wykonaj_przydzial(self.plan)
        self.assertEqual([w['pk'] for w in dane['1'][str(self.akt.pk)]['pracownicy']], [apt.pk])
        self.assertNotIn('0', dane)

    # Jedno miejsce, dwie osoby: wygrywa ta z właściwego działu, choć druga ma ocenę 50
    def test_a_zgodny_dzial_wygrywa_mimo_nizszej_kompetencji(self):
        dobry_dzial = Pracownik.objects.create(
            imie='Ana', nazwisko='Zgodna', dzial='Outbound', departament='ZZ', zmiana='A',
        )
        zly_dzial = Pracownik.objects.create(
            imie='Bea', nazwisko='Niezgodna', dzial='Inbound', departament='ZZ', zmiana='A',
        )
        KompetencjaPracownika.objects.create(pracownik=zly_dzial, aktywnosc=self.akt, wynik=50)
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)  # capacity=1 — jedno miejsce

        dane = _wykonaj_przydzial(self.plan)
        przydzieleni = {w['pk'] for w in dane['1'][str(self.akt.pk)]['pracownicy']}
        self.assertEqual(przydzieleni, {dobry_dzial.pk})

    # Osoba ze zmiany B nie trafia na zmianę A, nawet gdy miejsce zostaje puste
    def test_b_pracownik_z_niezgodna_zmiana_nigdy_nie_pojawia_sie_w_przydziale(self):
        zla_zmiana = Pracownik.objects.create(
            imie='Cezary', nazwisko='ZlaZmiana', dzial='Outbound', departament='ZZ', zmiana='B',
        )
        KompetencjaPracownika.objects.create(pracownik=zla_zmiana, aktywnosc=self.akt, wynik=50)
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)

        dane = _wykonaj_przydzial(self.plan)
        for zmiana_klucz, zmiana_dane in dane.items():
            if zmiana_klucz == '__ostrzezenia_dzialow__':
                continue
            for akt_klucz, akt_dane in zmiana_dane.items():
                if akt_klucz == '__fillers__':
                    continue  # filler = NIE przydzielony; zla_zmiana ma tu prawo się pojawić
                pks = {w['pk'] for w in akt_dane.get('pracownicy', [])}
                self.assertNotIn(zla_zmiana.pk, pks)

    # Osoba bez oceny też może dostać pracę, a jej wynik pozostaje pusty
    def test_d_brak_oceny_kompetencji_nie_wywala_wyjatku(self):
        pracownik = Pracownik.objects.create(
            imie='Dorota', nazwisko='BrakOceny', dzial='Outbound', departament='ZZ', zmiana='A',
        )
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)

        dane = _wykonaj_przydzial(self.plan)  # nie powinno rzucić wyjątku
        przydzieleni = {w['pk']: w for w in dane['1'][str(self.akt.pk)]['pracownicy']}
        self.assertIn(pracownik.pk, przydzieleni)
        self.assertIsNone(przydzieleni[pracownik.pk]['wynik'])

    # Dwa miejsca i pięć osób: dwie dostają pracę, trzy trafiają do nieprzydzielonych
    def test_pojemnosc_jest_respektowana(self):
        for i in range(5):
            Pracownik.objects.create(
                imie=f'P{i}', nazwisko=f'Rowny{i}', dzial='Outbound', departament='ZZ', zmiana='A',
            )
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=2)  # capacity=2

        dane = _wykonaj_przydzial(self.plan)
        akt_dane = dane['1'][str(self.akt.pk)]
        self.assertEqual(len(akt_dane['pracownicy']), 2)
        self.assertEqual(len(dane['1']['__fillers__']['pracownicy']), 3)

    # Osoba na zwolnieniu nie dostaje pracy i jest pokazana jako nieobecna
    def test_nieobecny_wykluczony_mimo_idealnego_dopasowania(self):
        from .models import AbsencjaPracownika
        self.plan.data_planu = '2026-08-03'
        self.plan.save()
        pracownik = Pracownik.objects.create(
            imie='Ewa', nazwisko='Nieobecna', dzial='Outbound', departament='ZZ', zmiana='A',
        )
        KompetencjaPracownika.objects.create(pracownik=pracownik, aktywnosc=self.akt, wynik=50)
        AbsencjaPracownika.objects.create(pracownik=pracownik, data='2026-08-03', typ='L4')
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)

        dane = _wykonaj_przydzial(self.plan)
        przydzieleni = {w['pk'] for w in dane['1'][str(self.akt.pk)]['pracownicy']}
        self.assertNotIn(pracownik.pk, przydzieleni)
        fillerzy = {w['pk']: w for w in dane['1']['__fillers__']['pracownicy']}
        self.assertIn(pracownik.pk, fillerzy)
        self.assertEqual(fillerzy[pracownik.pk]['powod'], 'nieobecny')

    # Pracownik etatowy ma pierwszeństwo przed agencyjnym
    def test_apt_nigdy_nie_wypiera_etatowego_pracownika(self):
        from .models import KolumnaAPT, OcenaAPT
        etat = Pracownik.objects.create(
            imie='Filip', nazwisko='Etatowy', dzial='Outbound', departament='ZZ', zmiana='A',
        )
        apt = PracownikAPT.objects.create(
            imie='Grazyna', nazwisko='Agencyjna', nazwa_agencji='Agencja X', grupa='A-1',
        )
        kolumna = KolumnaAPT.objects.create(numer_kolumny=1, nazwa_dzialu='Outbound')
        OcenaAPT.objects.create(pracownik_apt=apt, numer_kolumny=kolumna.numer_kolumny, ocena=50)
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)  # capacity=1

        dane = _wykonaj_przydzial(self.plan)
        przydzieleni = dane['1'][str(self.akt.pk)]['pracownicy']
        self.assertEqual(len(przydzieleni), 1)
        self.assertEqual(przydzieleni[0]['pk'], etat.pk)
        self.assertFalse(przydzieleni[0]['apt'])

    # Trzy osoby agencyjne ze zmiany A i po jednym miejscu na dwóch zmianach:
    # druga osoba zapełnia lukę na drugiej zmianie, trzecia zostaje bez pracy
    def test_apt_bez_miejsca_wypelnia_luke_na_innej_zmianie(self):
        for i in range(3):
            PracownikAPT.objects.create(
                imie=f'Apt{i}', nazwisko=f'Agencyjny{i}', nazwa_agencji='X', grupa='A-1',
            )
        self._zapotrzebowanie(self.akt, zmiana=1, liczba_osob=1)
        self._zapotrzebowanie(self.akt, zmiana=2, liczba_osob=1)

        dane = _wykonaj_przydzial(self.plan)
        klucz = str(self.akt.pk)
        self.assertEqual(len(dane['1'][klucz]['pracownicy']), 1)
        self.assertEqual(len(dane['2'][klucz]['pracownicy']), 1)
        # Trzecia osoba zostaje bez miejsca, a każda widnieje dokładnie raz
        fillers = dane['1']['__fillers__']
        self.assertEqual(len(fillers['pracownicy']), 1)
        self.assertEqual(fillers['wymagana'], 1)
        self.assertEqual(sum(fillers['powody'].values()), 1)
        pks = [w['pk'] for z in dane.values() for a in z.values() for w in a['pracownicy']]
        self.assertEqual(len(pks), 3)
        self.assertEqual(len(set(pks)), 3)

    # Zmiana D (klucz „4”) pojawia się w wyniku razem ze swoim pracownikiem
    def test_shift_d_smoke(self):
        akt_prasa = Aktywnosc.objects.create(nazwa='Prasa KDR', dzial='Prasa')
        pracownik_d = Pracownik.objects.create(
            imie='Hubert', nazwisko='ZmianaD', dzial='Prasa', departament='PR', zmiana_grupa='D-1',
        )
        self._zapotrzebowanie(akt_prasa, zmiana=1, liczba_osob=1)

        dane = _wykonaj_przydzial(self.plan)
        self.assertIn('4', dane)
        pks_d = {w['pk'] for akt in dane['4'].values() if isinstance(akt, dict)
                 for w in akt.get('pracownicy', [])}
        self.assertIn(pracownik_d.pk, pks_d)


class PrzydzialShiftComplianceTestCase(TestCase):
    """Regresja dla kryterium akceptacji: 'żadne przypisanie nie narusza zgodności zmiany'.

    Wyjątek zaprojektowany świadomie: pracownicy "bez zmiany" (puste `zmiana` I
    `zmiana_grupa`) są celowo zwolnieni z P1 i mogą wypełnić lukę w dowolnej
    zmianie 1-3 (patrz komentarz w _wykonaj_przydzial) — to nie jest naruszenie
    zgodności zmiany, tylko brak zadeklarowanej preferencji. Znaleziono to
    rozróżnienie podczas ręcznej weryfikacji na realnych danych (2 przypadki
    zgłoszone przez naiwne sprawdzenie pasuje_zmiana() okazały się być właśnie
    tym wyjątkiem, nie błędem)."""

    # Obsadza trzy zmiany naraz i sprawdza po kolei każdą przydzieloną osobę
    def test_zero_naruszen_zgodnosci_zmiany(self):
        KonfiguracjaZmian.pobierz()
        plan = PlanDzienny.objects.create(nazwa_pliku='compliance.xlsx')
        litera_map = KonfiguracjaZmian.pobierz().jako_slownik()

        akt = Aktywnosc.objects.create(nazwa='RETAIL Przyjęcia kwarantanna', dzial='Outbound')
        for litera, zmiana in (('A', 1), ('B', 2), ('C', 3)):
            for i in range(2):
                Pracownik.objects.create(
                    imie=f'{litera}{i}', nazwisko=f'Zm{litera}{i}',
                    dzial='Outbound', departament='ZZ', zmiana=litera,
                )
            ZapotrzebowanieGodzinowe.objects.create(
                plan=plan, aktywnosc=akt, zmiana=zmiana, godzina=8, liczba_osob=3,
            )
        # Pracownik "bez zmiany" — powinien móc wypełnić lukę w zmianie 1-3 (wyjątek),
        # ale NIE powinien liczyć się jako naruszenie P1.
        bez_zmiany = Pracownik.objects.create(
            imie='Iza', nazwisko='BezZmiany', dzial='Outbound', departament='ZZ',
        )

        dane = _wykonaj_przydzial(plan)
        pk_to_prac = {p.pk: p for p in Pracownik.objects.all()}
        for zmiana_klucz in ('1', '2', '3', '4'):
            if zmiana_klucz not in dane:
                continue
            litera = litera_map[int(zmiana_klucz)]
            for akt_klucz, akt_dane in dane[zmiana_klucz].items():
                if akt_klucz == '__fillers__':
                    continue
                for w in akt_dane['pracownicy']:
                    if w.get('apt'):
                        continue
                    pracownik = pk_to_prac[w['pk']]
                    ma_deklarowana_zmiane = bool(
                        (pracownik.zmiana or '').strip() or (pracownik.zmiana_grupa or '').strip()
                    )
                    if not ma_deklarowana_zmiane:
                        continue  # wyjątek "bez zmiany" — brak deklaracji, nie naruszenie
                    self.assertTrue(
                        pasuje_zmiana(pracownik, litera),
                        f"{pracownik} przydzielony do zmiany {litera}, do której nie pasuje",
                    )


# ── Eksport wyniku przydziału do Excela ───────────────────────────────────────

class EksportPrzydzialuExcelTestCase(TestCase):
    """Eksport `PrzydzialDzienny.dane` → .xlsx: arkusze, wiersze i widok pobierania."""

    DANE = {
        '1': {
            '10': {'nazwa': 'Kompletacja', 'dzial': 'FF', 'wymagana': 2, 'godziny': {},
                   'pracownicy': [
                       {'pk': 1, 'imie': 'Jan', 'nazwisko': 'Nowak', 'zmiana_grupa': 'A',
                        'wynik': 7.5, 'apt': False, 'dzial_ok': True, 'fuzzy_score': 1.0,
                        'kompetencja_uzyta': 7.5},
                   ]},
            '__fillers__': {'nazwa': '(bez przypisanej aktywności)', 'dzial': '', 'wymagana': 1,
                            'pracownicy': [
                                {'pk': 2, 'imie': 'Ewa', 'nazwisko': 'Kowal', 'zmiana_grupa': 'A',
                                 'nieobecny': True, 'powod': 'nieobecny', 'apt': False},
                            ]},
        },
        '__ostrzezenia_dzialow__': ['Dział X vs Y: podobieństwo 0.75'],
    }

    # Plik ma pięć arkuszy, a w nich właściwe dane w wybranych komórkach
    def test_skoroszyt_zawiera_arkusze_i_wiersze(self):
        from types import SimpleNamespace

        from .eksport_excel import buduj_skoroszyt
        plan = SimpleNamespace(nazwa_pliku='plan.xlsx', data_planu=None)
        wb = buduj_skoroszyt(plan, self.DANE, {1: 'A'})
        self.assertEqual(wb.sheetnames,
                         ['Podsumowanie', 'Przydział', 'Obsadzenie', 'Nieprzydzieleni', 'Ostrzeżenia'])
        self.assertEqual(wb['Przydział']['D2'].value, 'Nowak')
        self.assertEqual(wb['Obsadzenie']['G2'].value, 1)  # brak 1 osoby
        self.assertEqual(wb['Obsadzenie']['H2'].value, 'Niepełna')
        self.assertEqual(wb['Nieprzydzieleni']['G2'].value, 'Nieobecny')
        self.assertEqual(wb['Podsumowanie']['A8'].value, 'Zmiana I (6–13) [A]')

    # Kolory ocen w Excelu są liczone od 0 do 50
    def test_skala_kompetencji_w_excelu_to_0_50(self):
        from types import SimpleNamespace

        from .eksport_excel import buduj_skoroszyt
        plan = SimpleNamespace(nazwa_pliku='plan.xlsx', data_planu=None)
        ws = buduj_skoroszyt(plan, self.DANE, {1: 'A'})['Przydział']
        self.assertEqual(ws['H1'].value, 'Kompetencja (0–50)')
        skala = [r.colorScale for z in ws.conditional_formatting for r in z.rules][0]
        self.assertEqual([c.val for c in skala.cfvo], [0, 25, 50])

    # Ostrzeżenie o podobnych działach widać na stronie wyników
    def test_strona_wynikow_pokazuje_ostrzezenia_dzialow(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        self.client.force_login(get_user_model().objects.create_superuser(username='w', password='x'))
        plan = PlanDzienny.objects.create(nazwa_pliku='plan.xlsx')
        PrzydzialDzienny.objects.create(plan=plan, dane=self.DANE)
        resp = self.client.get(reverse('pracownicy:wyniki_przydzialu', args=[plan.pk]), secure=True)
        self.assertContains(resp, 'Dział X vs Y: podobieństwo 0.75')

    # Etatowy i agencyjny mogą mieć ten sam numer w bazie (tu 7).
    # Okienko osoby nie może pomieszać ich danych
    def test_okienko_nie_myli_etatowego_z_apt_o_tym_samym_numerze(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        etat = Pracownik.objects.create(pk=7, imie='Jan', nazwisko='Etatowy')
        PracownikAPT.objects.create(pk=7, imie='Ola', nazwisko='Agencyjna', nazwa_agencji='X')
        akt = Aktywnosc.objects.create(nazwa='RETAIL Przyjęcia kwarantanna', dzial='Inbound')
        KompetencjaPracownika.objects.create(pracownik=etat, aktywnosc=akt, wynik=40)

        # Skrót: jedna osoba w takiej postaci, w jakiej zapisuje ją przydział
        def wpis(imie, nazwisko, apt):
            return {'pk': 7, 'imie': imie, 'nazwisko': nazwisko, 'zmiana_grupa': 'A',
                    'wynik': 30.0, 'apt': apt}
        plan = PlanDzienny.objects.create(nazwa_pliku='plan.xlsx')
        PrzydzialDzienny.objects.create(plan=plan, dane={'1': {str(akt.pk): {
            'nazwa': akt.nazwa, 'dzial': akt.dzial, 'wymagana': 2, 'godziny': {},
            'pracownicy': [wpis('Jan', 'Etatowy', False), wpis('Ola', 'Agencyjna', True)],
        }}})
        self.client.force_login(get_user_model().objects.create_superuser(username='m', password='x'))
        resp = self.client.get(reverse('pracownicy:wyniki_przydzialu', args=[plan.pk]), secure=True)

        # Przyciski na stronie wskazują te same klucze, które są w danych okienka
        self.assertContains(resp, 'data-prac-pk="etat-7"')
        self.assertContains(resp, 'data-prac-pk="apt-7"')
        dane = resp.context['worker_data']
        self.assertEqual(dane['etat-7']['nazwisko'], 'Etatowy')
        self.assertEqual(len(dane['etat-7']['top_komp']), 1)
        self.assertEqual(len(dane['etat-7']['group_rankings']), 1)
        # Agencyjna nie może odziedziczyć kompetencji ani rankingu etatowego
        self.assertEqual(dane['apt-7']['nazwisko'], 'Agencyjna')
        self.assertEqual(dane['apt-7']['top_komp'], [])
        self.assertEqual(dane['apt-7']['group_rankings'], [])
        w_czynnosci = {w['nazwisko']: w['top_komp']
                       for w in resp.context['modal_data'][f'1-{akt.pk}']['workers']}
        self.assertEqual(len(w_czynnosci['Etatowy']), 1)
        self.assertEqual(w_czynnosci['Agencyjna'], [])

    # Ta sama nazwa czynności występuje na dwóch zmianach i w dwóch działach.
    # Okienko ma pokazać tylko osoby z klikniętego miejsca
    def test_okienko_czynnosci_pokazuje_osoby_z_kliknietej_zmiany_i_dzialu(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        # Skrót: jedna czynność z jedną przydzieloną osobą
        def akt(dzial, pk, nazwisko):
            return {'nazwa': 'Pakowanie', 'dzial': dzial, 'wymagana': 1, 'godziny': {},
                    'pracownicy': [{'pk': pk, 'imie': 'Jan', 'nazwisko': nazwisko,
                                    'zmiana_grupa': '', 'wynik': 30.0, 'apt': False}]}
        plan = PlanDzienny.objects.create(nazwa_pliku='plan.xlsx')
        PrzydzialDzienny.objects.create(plan=plan, dane={
            '1': {'10': akt('OB', 1, 'PierwszaOB'), '11': akt('FF', 2, 'PierwszaFF')},
            '2': {'10': akt('OB', 3, 'DrugaOB')},
        })
        self.client.force_login(get_user_model().objects.create_superuser(username='c', password='x'))
        resp = self.client.get(reverse('pracownicy:wyniki_przydzialu', args=[plan.pk]), secure=True)

        oczekiwane = {'1-10': 'PierwszaOB', '1-11': 'PierwszaFF', '2-10': 'DrugaOB'}
        for klucz, nazwisko in oczekiwane.items():
            self.assertContains(resp, f'data-akt-klucz="{klucz}"')
            okienko = resp.context['modal_data'][klucz]
            self.assertEqual([w['nazwisko'] for w in okienko['workers']], [nazwisko])
        self.assertEqual(resp.context['modal_data']['2-10']['zmiana'], 'Zmiana II (14–21)')

    # Przycisk pobierania zwraca prawdziwy plik Excel z bezpieczną nazwą
    def test_widok_zwraca_plik_xlsx(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        user = get_user_model().objects.create_superuser(username='t', password='x')
        self.client.force_login(user)
        plan = PlanDzienny.objects.create(nazwa_pliku='Plan ŁÓDŹ 01.xlsx')
        PrzydzialDzienny.objects.create(plan=plan, dane=self.DANE)
        resp = self.client.get(reverse('pracownicy:eksport_przydzialu_xlsx', args=[plan.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('spreadsheetml', resp['Content-Type'])
        self.assertIn('przydzial_Plan_D_01.xlsx', resp['Content-Disposition'])
        self.assertTrue(resp.content.startswith(b'PK'))  # zip = poprawny .xlsx
