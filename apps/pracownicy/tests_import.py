# ==============================================================================
# DLA MANAGERA | Testy importu pracowników
# ------------------------------------------------------------------------------
# Co robi: tworzy małe pliki Excel z wymyślonymi osobami, wgrywa je tak jak użytkownik
# i sprawdza, że import niczego po cichu nie gubi: ocen, zmian, nieobecności ani
# osób o tym samym imieniu i nazwisku.
# ==============================================================================
import io
import json
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook

from apps.konta.models import Profil
from .models import (
    AbsencjaPracownika, Aktywnosc, KonfiguracjaZmian, OcenaAPT, PlanDzienny, Pracownik, PracownikAPT,
    PrzydzialDzienny, ZapotrzebowanieGodzinowe,
)
from .parsers.plan_dzienny import parsuj_plan_dzienny
from .views.import_apt import _zapisz_pracownikow_apt
from .views.przydzial import _dept_matches_akt, _znany_departament

# Dzień użyty w grafiku nieobecności
DZIEN = date(2027, 1, 4)


# Zamienia skoroszyt na plik, taki jak wysłany z przeglądarki
def _plik(wb, nazwa):
    bufor = io.BytesIO()
    wb.save(bufor)
    return SimpleUploadedFile(nazwa, bufor.getvalue())


# Plik kompetencji. Osoba: (nazwisko, imię, numer, data zatrudnienia, zmiana, ocena[, departament])
def _kompetencje(*osoby):
    # Układ jak w prawdziwym pliku: wiersze 3-5 to nagłówki ocen, od 7. wiersza osoby
    wb = Workbook()
    ws = wb.active
    ws.title = 'Wynik finalny'
    for _ in range(2):
        ws.append(['x'])
    ws.append([None] * 14 + ['Outbound'])
    ws.append([None] * 14 + ['Pakowanie'])
    ws.append([None] * 14 + ['Pakowanie paczek'])
    ws.append(['Departament', 'Nazwisko', 'Imię'])
    for nazwisko, imie, nr, zatrudniony, zmiana, ocena, *dept in osoby:
        ws.append([dept[0] if dept else 'OB', nazwisko, imie, None, None, nr, zatrudniony,
                   None, None, None, zmiana, None, None, None, ocena])
    return _plik(wb, 'kompetencje.xlsx')


# Plik struktury. Arkusz → osoby: (nazwisko, imię, numer, data zatrudnienia, zmiana, czy nieobecna)
def _struktura(**arkusze):
    # Układ jak w prawdziwym pliku: nagłówki w 6. wierszu, osoby od 7.
    wb = Workbook()
    wb.remove(wb.active)
    for kod, osoby in arkusze.items():
        ws = wb.create_sheet(f'Struktura {kod}')
        for _ in range(5):
            ws.append(['x'])
        ws.append(['Nazwisko', 'Imię', 'Nr ewidencyjny', 'Data zatrudnienia', 'Zmiana', DZIEN])
        for *dane, nieobecna in osoby:
            ws.append([*dane, 'Nieobecny' if nieobecna else 'A'])
    return _plik(wb, 'struktura.xlsx')


# Import pracowników etatowych: dwa pliki, podgląd, zatwierdzenie
class ImportPracownikowTestCase(TestCase):
    # Jedno konto HR wspólne dla wszystkich testów
    @classmethod
    def setUpTestData(cls):
        cls.hr = User.objects.create_user('hr')
        Profil.objects.create(uzytkownik=cls.hr, rola='hr')

    # Podglądy trafiają do osobnego folderu tymczasowego, a nie do prawdziwego tmp/
    def setUp(self):
        katalog = tempfile.TemporaryDirectory()
        self.addCleanup(katalog.cleanup)
        self.tmp = Path(katalog.name) / 'tmp'
        self.tmp.mkdir()
        ustawienia = override_settings(BASE_DIR=Path(katalog.name))
        ustawienia.enable()
        self.addCleanup(ustawienia.disable)
        self.client.force_login(self.hr)

    # Udaje wysłanie formularza importu
    def _wyslij(self, **dane):
        return self.client.post(reverse('import_danych:import_pracownicy'), dane, secure=True)

    # Wgrywa oba pliki i sprawdza, że pojawił się podgląd
    def _podglad(self, kompetencje, struktura):
        odp = self._wyslij(action='upload', plik_kompetencje=kompetencje, plik_struktura=struktura)
        self.assertIn('tmp_uuid', odp.context, [str(m) for m in odp.context['messages']])
        return odp

    # Cała droga: wgranie, podgląd, zatwierdzenie. Zwraca ostrzeżenia z podglądu
    def _importuj(self, kompetencje, struktura):
        odp = self._podglad(kompetencje, struktura)
        self._wyslij(action='confirm', tmp_uuid=odp.context['tmp_uuid'])
        return ' '.join(odp.context['ostrzezenia'])

    # Skrót stanu bazy: (zmiana, ocena, liczba nieobecności) każdej osoby
    def _stan(self):
        return {
            (p.zmiana, k.wynik if (k := p.kompetencje.first()) else None, p.absencje.count())
            for p in Pracownik.objects.all()
        }

    # ── Dane z obu plików ────────────────────────────────────────────────────

    # Ocena pochodzi z pierwszego pliku, a zmiana i nieobecność z drugiego
    def test_dane_z_obu_plikow_trafiaja_do_jednej_osoby(self):
        ostrzezenia = self._importuj(_kompetencje(('Nowak', 'Jan', None, None, 'C', 40)),
                                     _struktura(OB=[('Nowak', 'Jan', None, None, 'B', True)]))
        self.assertEqual(self._stan(), {('B', 40, 1)})  # zmiana ze struktury, nie z kompetencji
        self.assertEqual(AbsencjaPracownika.objects.get().data, DZIEN)
        self.assertEqual(ostrzezenia, '')

    # Jeden plik albo plik bez potrzebnych danych: import się zatrzymuje, baza zostaje
    def test_niepelny_import_jest_zablokowany(self):
        Pracownik.objects.create(imie='Ewa', nazwisko='Dotychczasowa', zmiana='A')
        osoba_k, osoba_s = ('Nowak', 'Jan', None, None, 'A', 40), ('Nowak', 'Jan', None, None, 'A', False)
        przypadki = {
            'tylko kompetencje': {'plik_kompetencje': _kompetencje(osoba_k)},
            'tylko struktura': {'plik_struktura': _struktura(OB=[osoba_s])},
            'brak ocen': {'plik_kompetencje': _kompetencje((*osoba_k[:5], None)),
                          'plik_struktura': _struktura(OB=[osoba_s])},
            'zły arkusz': {'plik_kompetencje': _kompetencje(osoba_k), 'plik_struktura': _struktura(XX=[osoba_s])},
        }
        for nazwa, pliki in przypadki.items():
            with self.subTest(nazwa):
                odp = self._wyslij(action='upload', **pliki)
                self.assertNotIn('tmp_uuid', odp.context)
                self.assertTrue(list(odp.context['messages']))
                self.assertFalse(any(self.tmp.iterdir()))
                self.assertEqual(Pracownik.objects.get().nazwisko, 'Dotychczasowa')

    # Każdy rodzaj braku ma mieć swoje ostrzeżenie
    def test_podglad_ostrzega_o_brakach(self):
        for i in range(10):
            Pracownik.objects.create(imie='X', nazwisko=f'Stary{i}')
        AbsencjaPracownika.objects.create(pracownik=Pracownik.objects.first(), data=DZIEN, typ='Nieobecny')
        odp = self._podglad(
            _kompetencje(('Nowak', 'Jan', None, None, 'A', 40), ('Lis', 'Ola', None, None, 'A', 30),
                         ('Agencyjny', 'Adam', None, None, 'A', 20, 'APT 1'),
                         ('Inny', 'Iwo', None, None, 'A', 20, '#N/A')),
            _struktura(OB=[('Nowak', 'Jan', None, None, 'A', False), ('Inny', 'Iwo', None, None, 'A', False),
                           ('Nowa', 'Ewa', None, None, 'A', False)]))
        tekst = ' '.join(odp.context['ostrzezenia'])
        self.assertIn('pracowników spadnie z 10 do 5', tekst)
        self.assertIn('nie ma żadnych absencji', tekst)
        self.assertIn('Brak w pliku struktury: 1 os. (Lis Ola)', tekst)  # bez agencyjnego, on ma tak być
        self.assertIn('Bez żadnej oceny: 1 os. (Nowa Ewa)', tekst)
        self.assertIn('„#N/A” (osób: 1)', tekst)
        self.assertContains(odp, 'teraz w bazie: 10')

    # Podgląd zapisany przed aktualizacją programu trzymał absencje w innym miejscu
    def test_podglad_ze_starej_wersji_jest_odrzucany(self):
        Pracownik.objects.create(imie='Ewa', nazwisko='Dotychczasowa')
        numer = '12345678-1234-4234-8234-123456789abc'
        (self.tmp / f'{numer}.json').write_text(json.dumps({
            'pracownicy': [{'imie': 'Jan', 'nazwisko': 'Nowak'}], 'stats': {},
            'absencje': [{'pracownik_klucz': 'Nowak|Jan', 'data': '2027-01-04', 'typ': 'Nieobecny'}]}))
        self._wyslij(action='confirm', tmp_uuid=numer)
        self.assertEqual(Pracownik.objects.get().nazwisko, 'Dotychczasowa')

    # ── Imiennicy ────────────────────────────────────────────────────────────

    # W strukturze kolejność jest odwrotna, więc samo nazwisko i kolejność dałyby zły wynik
    def test_imiennicy_rozpoznani_po_numerze(self):
        ostrzezenia = self._importuj(
            _kompetencje(('Nowak', 'Jan', '00111', None, None, 10), ('Nowak', 'Jan', 222, None, None, 50)),
            _struktura(OB=[('Nowak', 'Jan', 222, None, 'B', True), ('Nowak', 'Jan', 111, None, 'A', False)]))
        self.assertEqual(self._stan(), {('A', 10, 0), ('B', 50, 1)})
        self.assertIn('Nowak Jan: ta osoba występuje 2 razy', ostrzezenia)

    # Brak numeru: osoby odróżnia data zatrudnienia, nawet gdy są w różnych arkuszach
    def test_imiennicy_bez_numeru_rozpoznani_po_dacie_zatrudnienia(self):
        d1, d2 = date(2020, 1, 1), date(2024, 5, 6)
        self._importuj(
            _kompetencje(('Nowak', 'Jan', None, d1, None, 10), ('Nowak', 'Jan', None, d2, None, 50)),
            _struktura(OB=[('Nowak', 'Jan', None, d2, 'B', True)], FF=[('Nowak', 'Jan', None, d1, 'A', False)]))
        self.assertEqual(self._stan(), {('A', 10, 0), ('B', 50, 1)})

    # Brak numeru i daty: pozostaje litera zmiany
    def test_imiennicy_bez_numeru_i_daty_rozpoznani_po_zmianie(self):
        self._importuj(
            _kompetencje(('Nowak', 'Jan', None, None, 'A', 10), ('Nowak', 'Jan', None, None, 'B', 50)),
            _struktura(OB=[('Nowak', 'Jan', None, None, 'B', True), ('Nowak', 'Jan', None, None, 'A', False)]))
        self.assertEqual(self._stan(), {('A', 10, 0), ('B', 50, 1)})

    # Ten sam numer w dwóch wierszach to jedna osoba, a nie imiennicy
    def test_powtorzony_wiersz_z_tym_samym_numerem_to_jedna_osoba(self):
        ostrzezenia = self._importuj(
            _kompetencje(('Nowak', 'Jan', 111, None, None, 10), ('Nowak', 'Jan', 111, None, None, 10)),
            _struktura(OB=[('Nowak', 'Jan', 111, None, 'A', True), ('Nowak', 'Jan', 111, None, 'A', True)]))
        self.assertEqual(self._stan(), {('A', 10, 1)})
        self.assertEqual(ostrzezenia, '')

    # Bez numeru i daty nie da się rozstrzygnąć, więc system łączy wpisy, ale o tym mówi
    def test_osoba_w_dwoch_arkuszach_jest_laczona_z_ostrzezeniem(self):
        ostrzezenia = self._importuj(
            _kompetencje(('Nowak', 'Jan', None, None, None, 10)),
            _struktura(OB=[('Nowak', 'Jan', None, None, 'A', False)], FF=[('Nowak', 'Jan', None, None, 'A', True)]))
        self.assertEqual(self._stan(), {('A', 10, 1)})
        self.assertIn('połączono w jedną osobę', ostrzezenia)


# Import pracowników agencyjnych (APT)
class ImportAptTestCase(TestCase):
    # Przykładowa osoba z agencji z jedną oceną
    def _osoba(self, agencja, ocena, nazwisko='Nowak'):
        return {'nazwisko': nazwisko, 'imie': 'Jan', 'nazwa_agencji': agencja, 'plec': '', 'grupa': '',
                'oceny': {'1': ocena}}

    # Agencja → (numer rekordu, ocena)
    def _stan(self):
        return {o.pracownik_apt.nazwa_agencji: (o.pracownik_apt_id, o.ocena) for o in OcenaAPT.objects.all()}

    # Drugi import w innej kolejności ma trafić w te same rekordy
    def test_imiennicy_apt_sa_osobno_i_zachowuja_rekordy(self):
        wynik = _zapisz_pracownikow_apt({'pracownicy_apt': [self._osoba('X', 1), self._osoba('Y', 2)]})
        self.assertEqual(wynik, {'utworzono': 2, 'zaktualizowano': 0, 'usunieto': 0})
        przed = self._stan()
        wynik = _zapisz_pracownikow_apt({'pracownicy_apt': [
            self._osoba('Y', 4), self._osoba('X', 3), self._osoba('X', 5, 'Nowy')]})
        self.assertEqual(wynik, {'utworzono': 1, 'zaktualizowano': 2, 'usunieto': 0})
        self.assertEqual(PracownikAPT.objects.get(pk=przed['X'][0]).oceny.get().ocena, 3)
        self.assertEqual(PracownikAPT.objects.get(pk=przed['Y'][0]).oceny.get().ocena, 4)

    # Kto zniknął z pliku, znika też z bazy. Jego imiennik zostaje
    def test_osoba_spoza_pliku_jest_usuwana(self):
        _zapisz_pracownikow_apt({'pracownicy_apt': [self._osoba('X', 1), self._osoba('Y', 2)]})
        wynik = _zapisz_pracownikow_apt({'pracownicy_apt': [self._osoba('Y', 2)]})
        self.assertEqual(wynik['usunieto'], 1)
        self.assertEqual(PracownikAPT.objects.get().nazwa_agencji, 'Y')


# Rozpoznawanie kodu departamentu z Excela
class KodDepartamentuTestCase(SimpleTestCase):
    # „OB.” z kropką to nadal Outbound
    def test_kropka_spacje_i_wielkosc_liter_nie_maja_znaczenia(self):
        for kod in ('OB', 'OB.', ' ob. ', 'Ob'):
            with self.subTest(kod):
                self.assertTrue(_dept_matches_akt(kod, 'Outbound'))
                self.assertFalse(_dept_matches_akt(kod, 'Zwroty'))

    # Pusty kod i agencje są w porządku, a „#N/A” ma wywołać ostrzeżenie
    def test_znane_i_nieznane_kody(self):
        for kod in ('', None, 'OB.', 'FF', 'APT 3'):
            self.assertTrue(_znany_departament(kod), kod)
        for kod in ('#N/A', 'XYZ'):
            self.assertFalse(_znany_departament(kod), kod)


# Szybkość strony z listą planów
class ListaPlanowTestCase(TestCase):
    # Duży wynik przydziału nie może być pobierany na listę (to on ją spowalniał)
    def test_lista_nie_pobiera_wyniku_przydzialu(self):
        user = User.objects.create_user('kierownik')
        Profil.objects.create(uzytkownik=user, rola='kierownik')
        self.client.force_login(user)
        plan = PlanDzienny.objects.create(nazwa_pliku='p.xlsx')
        PlanDzienny.objects.create(nazwa_pliku='bez-przydzialu.xlsx')
        PrzydzialDzienny.objects.create(plan=plan, dane={'1': {}})
        akt = Aktywnosc.objects.create(nazwa='Pakowanie', dzial='Outbound')
        for godzina in (6, 7):
            ZapotrzebowanieGodzinowe.objects.create(plan=plan, aktywnosc=akt, zmiana=1, godzina=godzina)
        with self.assertNumQueries(4) as zapytania:
            odp = self.client.get(reverse('pracownicy:plany_lista'), secure=True)
        self.assertFalse([z for z in zapytania.captured_queries if '"dane"' in z['sql']])
        wynik = {p.nazwa_pliku: (p.total_aktywnosci, p.total_rekordow) for p in odp.context['plany']}
        self.assertEqual(wynik, {'p.xlsx': (1, 2), 'bez-przydzialu.xlsx': (0, 0)})
        self.assertContains(odp, 'Wyniki przydziału')


# Zakładka „Inne” na liście pracowników
class ListaPracownikowTestCase(TestCase):
    # „Inne” pokazuje tylko osoby bez arkusza, a „Wszystkie” nadal wszystkich
    def test_zakladka_inne_pokazuje_tylko_osoby_bez_arkusza(self):
        self.client.force_login(User.objects.create_superuser('szef', password='x'))
        Pracownik.objects.create(imie='A', nazwisko='ZArkusza', arkusz='Struktura FF')
        Pracownik.objects.create(imie='B', nazwisko='BezArkusza')
        adres = reverse('pracownicy:lista')
        odp = self.client.get(adres, secure=True)
        self.assertEqual(len(odp.context['pracownicy']), 2)
        inne = next(t for t in odp.context['arkusze_tabs'] if t['skrot'] == 'Inne')
        odp = self.client.get(adres, {'arkusz': inne['value']}, secure=True)
        self.assertEqual([p.nazwisko for p in odp.context['pracownicy']], ['BezArkusza'])


# Import planu dziennego
class ImportPlanuTestCase(TestCase):
    # Formularz zaznacza litery zapisane w bazie, także po błędzie wgrywania
    def test_formularz_pokazuje_zapisane_litery(self):
        self.client.force_login(User.objects.create_superuser('szef', password='x'))
        cfg = KonfiguracjaZmian.pobierz()
        cfg.zmiana_1, cfg.zmiana_2, cfg.zmiana_3 = 'C', 'A', 'B'
        cfg.save()
        adres = reverse('import_danych:import_plan_zmianowy')
        zly_plik = {'action': 'upload', 'plik': SimpleUploadedFile('plan.txt', b'x')}
        for odp in (self.client.get(adres, secure=True),
                    self.client.post(adres, {'action': 'upload'}, secure=True),
                    self.client.post(adres, zly_plik, secure=True)):
            html = odp.content.decode()
            wybrane = [html.split(f'id="sel_{i}"')[1].split(' selected')[0][-2] for i in (1, 2, 3)]
            self.assertEqual(wybrane, ['C', 'A', 'B'])

    # Błąd formuły w godzinach: jedno ostrzeżenie na zmianę, z listą godzin
    def test_blad_formuly_w_godzinach_daje_ostrzezenie(self):
        wb = Workbook()
        ws = wb.active
        ws.title = 'PLAN NEW'
        ws.append(['Outbound', 'Bufor'])
        wiersz = ['Pakowanie'] + [None] * 40
        wiersz[11], wiersz[12], wiersz[13], wiersz[33] = '#REF!', 3, '#N/A', '#DIV/0!'
        ws.append(wiersz)
        wiersze, ostrzezenia = parsuj_plan_dzienny(_plik(wb, 'plan.xlsx'))
        self.assertEqual(len(ostrzezenia), 2)
        self.assertIn('zmiana I, godziny: 6, 8.', ostrzezenia[0])
        self.assertIn('zmiana III, godziny: 22.', ostrzezenia[1])
        self.assertEqual([wiersze[0].godziny[1][h] for h in (6, 7, 8)], [0, 3, 0])
