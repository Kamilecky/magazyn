# ==============================================================================
# DLA MANAGERA | Testy zabezpieczeń
# ------------------------------------------------------------------------------
# Co robi: odtwarza znane próby ataku i pomyłki, a potem sprawdza, że aplikacja je
# zatrzymuje: podstawiony plik importu, błąd w połowie importu, konto bez roli,
# formuła ukryta w nazwisku i zgadywanie hasła.
# ==============================================================================
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.konta.models import Profil
from .eksport_excel import buduj_skoroszyt
from .models import KolumnaAPT, PlanDzienny, Pracownik, PracownikAPT

IMPORTY = ('import_pracownicy', 'import_pracownicy_apt', 'import_plan_zmianowy')


# Tworzy konto testowe. Bez podanej roli powstaje konto bez uprawnień
def _konto(nazwa, rola=None):
    user = User.objects.create_user(username=nazwa, password='haslo-testowe')
    if rola:
        Profil.objects.create(uzytkownik=user, rola=rola)
    return user


# Import: podstawione pliki i błędy w połowie pracy
class ImportBezpieczenstwoTestCase(TestCase):
    # Przygotowanie przed każdym testem: osobny folder tymczasowy zamiast prawdziwego i zalogowane konto HR
    def setUp(self):
        katalog = tempfile.TemporaryDirectory()
        self.addCleanup(katalog.cleanup)
        self.baza = Path(katalog.name)
        (self.baza / 'tmp').mkdir()
        ustawienia = override_settings(BASE_DIR=self.baza)
        ustawienia.enable()
        self.addCleanup(ustawienia.disable)
        self.client.force_login(_konto('hr', 'hr'))

    # Udaje kliknięcie przycisku „Zatwierdź” na wybranym ekranie importu
    def _zatwierdz(self, widok, tmp_uuid):
        return self.client.post(reverse(f'import_danych:{widok}'),
                                {'action': 'confirm', 'tmp_uuid': tmp_uuid}, secure=True)

    # Atak: zamiast numeru podglądu ktoś wpisuje ścieżkę do innego pliku.
    # Plik „ofiara.json” musi przetrwać każdą próbę
    def test_import_nie_siega_poza_katalog_tmp(self):
        ofiara = self.baza / 'ofiara.json'
        ofiara.write_text('{}', encoding='utf-8')
        for widok in IMPORTY:
            for wartosc in ('../ofiara', '..\\ofiara', str(self.baza / 'ofiara'), ''):
                with self.subTest(widok=widok, wartosc=wartosc):
                    self.assertEqual(self._zatwierdz(widok, wartosc).status_code, 302)
                    self.assertTrue(ofiara.exists())

    # Zapisuje gotowy podgląd importu, tak jakby użytkownik wgrał plik
    def _podglad(self, dane):
        numer = '12345678-1234-4234-8234-123456789abc'
        (self.baza / 'tmp' / f'{numer}.json').write_text(json.dumps(dane), encoding='utf-8')
        return numer

    # Import kasuje starą listę i wpisuje nową. Gdy nowa jest błędna, stara musi zostać
    def test_blad_importu_nie_kasuje_pracownikow(self):
        Pracownik.objects.create(imie='Jan', nazwisko='Dotychczasowy')
        numer = self._podglad({'pracownicy': [{'imie': None, 'nazwisko': 'X'}], 'absencje': [], 'stats': {}})
        self._zatwierdz('import_pracownicy', numer)
        self.assertEqual(list(Pracownik.objects.values_list('nazwisko', flat=True)), ['Dotychczasowy'])

    # To samo dla pracowników agencyjnych
    def test_blad_importu_nie_kasuje_apt(self):
        PracownikAPT.objects.create(imie='Ola', nazwisko='Dotychczasowa', nazwa_agencji='X')
        numer = self._podglad({'pracownicy_apt': [
            {'imie': 'A', 'nazwisko': 'Nowa', 'oceny': {'1': 'to-nie-liczba'}}]})
        self._zatwierdz('import_pracownicy_apt', numer)
        self.assertEqual(list(PracownikAPT.objects.values_list('nazwisko', flat=True)), ['Dotychczasowa'])

    # Błędny plan nie może zostawić po sobie pustego wpisu na liście planów
    def test_blad_importu_planu_nie_zostawia_pustego_planu(self):
        numer = self._podglad({'stats': {'nazwa_pliku': 'p.xlsx'}, 'wiersze': [{'zly': 'wiersz'}]})
        self._zatwierdz('import_plan_zmianowy', numer)
        self.assertFalse(PlanDzienny.objects.exists())

    # Zabezpieczenia nie mogą przeszkadzać w zwykłym imporcie
    def test_poprawny_import_nadal_dziala(self):
        numer = self._podglad({'pracownicy': [{'imie': 'Ewa', 'nazwisko': 'Nowa'}], 'absencje': [],
                               'stats': {'total_pracownikow': 1, 'total_kompetencji': 0, 'total_absencji': 0}})
        self._zatwierdz('import_pracownicy', numer)
        self.assertEqual(Pracownik.objects.get().nazwisko, 'Nowa')
        self.assertFalse(any((self.baza / 'tmp').iterdir()))  # podgląd posprzątany

    # Opis kolumny APT wpisany na ekranie zapisuje się w bazie
    def test_zapis_mapowania_kolumn_apt(self):
        self.client.post(reverse('import_danych:import_pracownicy_apt'),
                         {'action': 'save_mapping', 'kolumna_1': 'Outbound'}, secure=True)
        self.assertEqual(KolumnaAPT.objects.get().nazwa_dzialu, 'Outbound')


# Kto widzi strony z danymi
class DostepBezRoliTestCase(TestCase):
    # Przygotowanie przed każdym testem: przykładowy plan i pracownik
    def setUp(self):
        self.plan = PlanDzienny.objects.create(nazwa_pliku='p.xlsx')
        self.pracownik = Pracownik.objects.create(imie='Jan', nazwisko='Test')

    # Lista sprawdzanych stron. Nową stronę z danymi warto dopisać tutaj
    def _adresy(self):
        return [
            reverse('pracownicy:lista'), reverse('pracownicy:plany_lista'),
            reverse('pracownicy:lista_pracownikow_apt'), reverse('pracownicy:macierz_procesowa'),
            reverse('pracownicy:kompetencje_pracownika', args=[self.pracownik.pk]),
            reverse('pracownicy:przydziel_plan', args=[self.plan.pk]),
            reverse('pracownicy:wyniki_przydzialu', args=[self.plan.pk]),
            reverse('pracownicy:eksport_przydzialu_xlsx', args=[self.plan.pk]),
            reverse('notatki:lista'), reverse('notatki:dodaj'), reverse('notatki:usun', args=[1]),
            reverse('stanowiska:lista'), reverse('stanowiska:podglad', args=[1]),
            reverse('przydzialy:dashboard'),
        ]

    # Samo zalogowanie nie wystarcza, potrzebna jest rola
    def test_konto_bez_roli_dostaje_403(self):
        self.client.force_login(_konto('bez-roli'))
        for adres in self._adresy():
            with self.subTest(adres=adres):
                self.assertEqual(self.client.get(adres, secure=True).status_code, 403)

    # Bez logowania każda z tych stron odsyła do logowania
    def test_niezalogowany_trafia_na_logowanie(self):
        for adres in self._adresy():
            with self.subTest(adres=adres):
                self.assertIn('/konta/login/', self.client.get(adres, secure=True)['Location'])

    # HR, kierownik i administrator normalnie otwierają listy (200 = strona działa)
    def test_role_maja_dostep(self):
        for rola in ('hr', 'kierownik', 'admin'):
            klient = Client()
            klient.force_login(_konto(rola, rola))
            for nazwa in ('pracownicy:lista', 'pracownicy:plany_lista', 'notatki:lista', 'stanowiska:lista'):
                with self.subTest(rola=rola, nazwa=nazwa):
                    self.assertEqual(klient.get(reverse(nazwa), secure=True).status_code, 200)


# Excel mógłby wykonać tekst zaczynający się od „=” jako formułę
class ExcelFormulyTestCase(TestCase):
    # Złośliwy tekst w nazwisku ma pozostać zwykłym tekstem w pobranym pliku
    def test_nazwisko_nie_staje_sie_formula(self):
        zle = '=HYPERLINK("http://zly.example","kliknij")'
        osoba = {'pk': 1, 'imie': zle, 'nazwisko': zle, 'zmiana_grupa': zle, 'wynik': 5, 'apt': False}
        dane = {'1': {'1': {'nazwa': zle, 'dzial': zle, 'wymagana': 1, 'pracownicy': [osoba]},
                      '__fillers__': {'pracownicy': [{**osoba, 'powod': 'no_match'}]}},
                '__ostrzezenia_dzialow__': [zle]}
        plik = tempfile.TemporaryFile()
        self.addCleanup(plik.close)
        buduj_skoroszyt(SimpleNamespace(nazwa_pliku=zle, data_planu=None), dane).save(plik)
        # Czytamy zapisany plik, bo to on trafia do użytkownika
        from openpyxl import load_workbook
        wb = load_workbook(plik)
        formuly = [c.value for ws in wb for w in ws.iter_rows() for c in w if c.data_type == 'f']
        self.assertTrue(formuly)  # własne sumy w Podsumowaniu nadal działają
        self.assertFalse([f for f in formuly if 'HYPERLINK' in f])
        self.assertEqual(wb['Przydział']['D2'].value, zle)  # treść się nie zmienia


# Blokada po 5 błędnych hasłach
class BlokadaLogowaniaTestCase(TestCase):
    # Próbuje się zalogować z podanego adresu IP i zwraca kod odpowiedzi
    def _loguj(self, nazwa, haslo, ip):
        return Client().post(reverse('login'), {'username': nazwa, 'password': haslo},
                             secure=True, REMOTE_ADDR=ip).status_code

    # Atakowane konto jest zablokowane (429) nawet z dobrym hasłem i z nowego adresu,
    # a druga osoba loguje się normalnie (302)
    def test_blokada_dotyczy_konta_a_nie_calego_biura(self):
        _konto('anna', 'hr')
        _konto('piotr', 'hr')
        for i in range(5):  # każda próba z innego adresu
            self._loguj('anna', 'zle', f'10.0.0.{i + 1}')
        self.assertEqual(self._loguj('anna', 'haslo-testowe', '10.0.0.99'), 429)
        self.assertEqual(self._loguj('piotr', 'haslo-testowe', '10.0.0.1'), 302)
