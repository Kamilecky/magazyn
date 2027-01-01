# Audyt długu technicznego: System Magazynowy

Data: 2027-01-01. Stan kodu: commit `f926fca` z gałęzi `main` oraz 67 niezacommitowanych plików (same komentarze).

> **Nie commituj tego pliku, dopóki repozytorium jest publiczne.** Opisuje niezałatane luki (TD-001, TD-008).

> **Stan napraw (2027-01-01):** TD-002, TD-003, TD-004 i TD-007 są naprawione w kodzie (jeszcze bez commita), a import pracowników (część TD-009) ma testy w `apps/pracownicy/tests_import.py`. Z TD-003 otwarte pozostaje pytanie, czy `PR` ma pasować do „KDR + Uzupełnienia”. Naprawione są też: TD-020, widoczność osób bez znanej zmiany (część TD-005), ostrzeżenia o błędach formuł w godzinach (część TD-006) i zakładka „Inne” (część TD-027). Reszta raportu opisuje stan sprzed napraw, więc numery linii w zmienionych plikach mogą się różnić.

## 1. Podsumowanie

Projekt jest mały (ok. 5 tys. linii Pythona bez migracji), ma czytelny podział na moduły i dobrze przemyślany silnik przydziału. Uprawnienia, CSRF, transakcje i walidacja importu są w dobrym stanie. Najsłabszym miejscem nie jest sam algorytm, tylko dane, które do niego wchodzą: import i mapowania po cichu gubią lub źle rozpoznają informacje, a użytkownik nie dostaje ostrzeżenia. Testy tego nie wykrywają, bo używają danych idealnych, a parsery Excela są niemal nietestowane (6–22% pokrycia).

Pięć najważniejszych problemów:

1. **TD-001**: repozytorium jest publiczne, a stare commity nadal udostępniają pliki z danymi osobowymi i kopię bazy.
2. **TD-002**: import tylko jednego z dwóch plików kasuje zmiany, działy i nieobecności albo wszystkie oceny.
3. **TD-003**: departament `OB.` (131 osób) nie jest rozpoznawany przez kropkę na końcu, co zmienia wynik przydziału.
4. **TD-007**: lista planów otwiera się ok. 1,8 s przy jednym planie, a przy pięciu samo zapytanie trwa ok. 12 s.
5. **TD-004**: dwie osoby o tym samym imieniu i nazwisku są po cichu łączone w jedną.

## 2. Mapa projektu

**Środowisko:** Python 3.13.3, Django 5.2.20, SQLite. Zależności: openpyxl, networkx, django-axes, whitenoise, django-environ, sqlparse. Interfejs to szablony Django i Bootstrap 5.3 z CDN. Nie ma zadań w tle ani integracji zewnętrznych.

| Moduł | Odpowiedzialność | Linie .py (z testami, bez migracji) |
|---|---|---:|
| `apps/pracownicy` | import Excela, pracownicy, plany, przydział, macierz, eksport | 5483 |
| `apps/konta` | logowanie, role, dekoratory dostępu | 294 |
| `apps/stanowiska` | katalog stanowisk (CRUD) | 270 |
| `apps/notatki` | wspólne notatki | 118 |
| `apps/przydzialy` | dashboard obsady (zaślepka) | 94 |
| `config` | ustawienia, adresy, strony błędów | 257 |
| `templates` | 28 szablonów HTML | 3936 |

**Zależności:** wszystkie moduły korzystają z `konta.decorators`. `przydzialy` czyta modele z `pracownicy` i `stanowiska`. Zależności cyklicznych brak.

**Modele:** `PlanDzienny` → `ZapotrzebowanieGodzinowe` → `Aktywnosc`. `Pracownik` → `KompetencjaPracownika`, `AbsencjaPracownika`. `PracownikAPT` → `OcenaAPT`. `PrzydzialDzienny` (wynik w JSON) 1:1 z planem. Do tego `KonfiguracjaZmian`, `KolumnaAPT`, `Stanowisko`, `Profil`, `Notatka`.

**Główny przepływ:** plik Excel → parser → podgląd w `tmp/*.json` → zatwierdzenie → baza → `_wykonaj_przydzial()` → JSON → strona wyników i eksport Excel.

**Największe funkcje:**

| Funkcja | Linie | Złożoność (radon) |
|---|---:|---:|
| `_wykonaj_przydzial` (`views/przydzial.py:119`) | 620 | 193 (F) |
| `wyniki_przydzialu` (`views/przydzial.py:780`) | 285 | 86 (F) |
| `import_pracownicy` (`views/import_etat.py:37`) | 187 | 30 (D) |
| `import_plan_zmianowy` (`views/import_plan.py:35`) | 150 | 21 (D) |
| `lista` (`views/crud.py:39`) | 129 | 30 (D) |

**Najczęściej zmieniane pliki** (35 commitów): `apps/pracownicy/views.py` 20 razy (dziś rozbity na katalog `views/`), `templates/base.html` 13, `stanowiska/views.py` 11, `lista.html` 10, `wyniki_przydzialu.html` 9, `settings.py` 9. Kod przydziału jest więc jednocześnie najbardziej złożony i najczęściej zmieniany.

**Wyniki narzędzi**

| Narzędzie | Wynik |
|---|---|
| `check` | 1 ostrzeżenie: `axes.W006` (świadomy wybór, patrz sekcja 5) |
| `check --deploy` | z `DEBUG=False` tylko `axes.W006`, z lokalnym `DEBUG=True` dodatkowo 5 oczekiwanych ostrzeżeń |
| `makemigrations --check` | brak zmian, wszystkie migracje wykonane |
| testy | 48 z 48 przechodzi, z `DEBUG=False` 8 z 48 nie przechodzi (TD-016) |
| pokrycie (z gałęziami, bez testów i migracji) | 65%: silnik 97%, `views/przydzial.py` 86%, parsery 6–22% |
| `ruff` (wybrane reguły) | głównie złożoność (11 funkcji), drobiazgi, brak błędów wykonania |
| `bandit` | 1 zgłoszenie: hasło w teście, fałszywy alarm |
| `pip-audit` | brak znanych podatności w `requirements.txt` |
| `vulture` | martwy kod, patrz TD-024 |

## 3. Tabela znalezisk

| ID | Tytuł | Kategoria | Priorytet | Nakład | Pewność |
|---|---|---|---|---|---|
| TD-001 | Dane osobowe i baza dostępne w starych commitach publicznego repozytorium | Bezpieczeństwo | Krytyczny | S | Wysoka |
| TD-002 | Import jednego pliku po cichu kasuje dane z drugiego | Spójność danych | Krytyczny | M | Wysoka |
| TD-003 | Departament `OB.` nie jest rozpoznawany | Błąd logiki | Wysoki | S | Wysoka |
| TD-004 | Osoby o tym samym imieniu i nazwisku są łączone | Modele i dane | Wysoki | M | Wysoka |
| TD-005 | Część osób znika z wyników, a oceny APT nie są używane | Błąd logiki | Wysoki | M | Wysoka |
| TD-006 | Import planu po cichu gubi zapotrzebowanie | Spójność danych | Wysoki | M | Wysoka |
| TD-007 | Lista planów zwalnia z każdym planem | Wydajność | Wysoki | S | Wysoka |
| TD-008 | XSS i brak potwierdzenia przy usuwaniu pracownika | Bezpieczeństwo | Wysoki | S | Wysoka |
| TD-009 | Parsery i zapis importu prawie bez testów | Testy | Wysoki | M | Wysoka |
| TD-010 | Brak kopii zapasowych | Utrzymanie | Wysoki | S | Średnia |
| TD-011 | Możliwa pętla przekierowań HTTPS na serwerze | Konfiguracja | Wysoki | S | Średnia |
| TD-012 | Historyczne wyniki zmieniają się po imporcie i zmianie konfiguracji | Modele i dane | Średni | M | Wysoka |
| TD-013 | Dwie bardzo duże funkcje i zdublowana logika zmiany D | Architektura | Średni | L | Wysoka |
| TD-014 | Miejsca zmiany D liczone dwa razy | Błąd logiki | Średni | S | Średnia |
| TD-015 | Jedna osoba może trafić na dwie zmiany | Błąd logiki | Średni | S | Wysoka |
| TD-016 | Testy zależą od `.env`, część sprawdza za mało | Testy | Średni | S | Wysoka |
| TD-017 | Nieaktualna instrukcja w aplikacji i dokumentacja | Utrzymanie | Średni | M | Wysoka |
| TD-018 | Wyjątki pokazywane użytkownikowi, ale nielogowane | Diagnostyka | Średni | S | Wysoka |
| TD-019 | Porzucone podglądy z danymi osobowymi w `tmp/` | Bezpieczeństwo | Średni | S | Wysoka |
| TD-020 | Formularz nie pokazuje zapisanych liter zmian | Frontend | Średni | S | Wysoka |
| TD-021 | Rozjazdy konfiguracji | Konfiguracja | Średni | S | Wysoka |
| TD-022 | Czynności wyszukiwane po samej nazwie | Modele i dane | Średni | S | Wysoka |
| TD-023 | Brak CI i dwa środowiska wirtualne | Utrzymanie | Średni | S | Wysoka |
| TD-024 | Martwy kod i nieużywane szablony | Jakość kodu | Niski | S | Wysoka |
| TD-025 | Ekrany obsady zawsze pokazują 0 | Architektura | Niski | S | Wysoka |
| TD-026 | Powtórzone stałe i funkcje pomocnicze | Jakość kodu | Niski | S | Wysoka |
| TD-027 | Drobne błędy interfejsu | Frontend | Niski | S | Wysoka |

Razem: 2 krytyczne, 9 wysokich, 12 średnich, 4 niskie.

## 4. Szczegóły znalezisk

Ścieżki zaczynające się od `views/`, `parsers/` i `przydzial_flow.py` są względem `apps/pracownicy/`.

### Krytyczne

#### TD-001. Dane osobowe i baza w starych commitach publicznego repozytorium
- **Lokalizacja:** GitHub, commity `9906e67` (5 plików `tmp/*.json`), `01eb125` i `51e94b5` (dodatkowo `db.sqlite3`).
- **Problem:** repozytorium jest publiczne. Gałęzie są już czyste (w `main` nie ma tych plików), ale GitHub nadal wydaje stare commity po ich numerze. Sprawdzono bez logowania, pobierając tylko listę nazw plików, a nie ich zawartość.
- **Skutek:** kto zna numer commita, może pobrać listy pracowników z nieobecnościami. `db.sqlite3` zawiera też tabelę kont, czyli skróty haseł.
- **Rozwiązanie:** natychmiast ustawić repozytorium jako prywatne. Następnie usunąć je i założyć od nowa z czystej historii albo poprosić GitHub Support o usunięcie tych commitów. Zmienić hasła kont, które były w tej bazie, i ocenić, czy trzeba zgłosić naruszenie danych.
- **Ryzyko naprawy:** małe. Przed usunięciem repozytorium upewnij się, że masz lokalnie obie gałęzie. Testy niepotrzebne.

#### TD-002. Import jednego pliku po cichu kasuje dane z drugiego
- **Lokalizacja:** `views/import_etat.py:81`, `:109-110`, `:232`, `templates/pracownicy/import_pracownicy.html:36-70`.
- **Problem:** oba pliki są opisane jako opcjonalne, a zapis zawsze zaczyna się od `Pracownik.objects.all().delete()`. Z pliku kompetencji celowo odrzucane są dział i zmiana:
  ```python
  _tylko_struktura = {'dzial', 'zmiana', 'zmiana_grupa'}
  ```
- **Skutek (potwierdzony eksperymentem):**
  - sam plik kompetencji: wszyscy tracą dział, zmianę i nieobecności. Algorytm traktuje ich jako osoby „bez zmiany”, więc nieobecna osoba z brygady B dostała miejsce na zmianie A;
  - sam plik struktury: znikają wszystkie oceny (dziś 12 620).

  Lista ostrzeżeń w podglądzie jest pusta. Ekran ostrzega ogólnie, że lista zostanie zastąpiona, ale nie mówi, czego zabraknie. Import może wykonać HR i kierownik, choć przycisk „Wyczyść wszystkich” jest zarezerwowany dla administratora.
- **Rozwiązanie:** wymagać obu plików. Jeśli import częściowy jest potrzebny, aktualizować tylko pola z danego pliku. W podglądzie pokazać porównanie „było / będzie” i zablokować zatwierdzenie przy dużym spadku liczb.
- **Ryzyko naprawy:** średnie, to zmiana na ścieżce kasującej dane. Najpierw testy: oba pliki, tylko jeden, powtórny import.

### Wysokie

#### TD-003. Departament `OB.` nie jest rozpoznawany
- **Lokalizacja:** `views/przydzial.py:57`, `:60-66`, `:83`, `:368`.
- **Problem:** słownik zna kod `OB`, a w danych jest `OB.` z kropką. `_DEPT_KEYWORDS.get('OB.')` zwraca pustą listę.
- **Skutek:** 131 osób z działu Outbound jest traktowanych jak osoby z obcego działu, z karą 10 000 punktów. Na kopii obecnych danych poprawka zmniejszyła liczbę przydziałów oznaczonych jako „zły dział” ze 126 do 57 (na 431 etatowych). Większość tych oznaczeń była fałszywa: osoby z `OB.` faktycznie skierowane poza Outbound to 32 przed poprawką i 27 po niej. Poprawka zmienia miejsce 78 osobom (korekta: wcześniej podano tu 162). Podobnie kod `PR` nie pasuje do żadnego działu planu: dział nazywa się „KDR + Uzupełnienia”, a słowa kluczowe to `pr`, `prasa`, `press`.
- **Rozwiązanie:** czyścić kod departamentu przy imporcie (spacje, kropki, wielkość liter). Nieznany kod pokazywać jako ostrzeżenie w podglądzie. Ustalić z biznesem, czy `PR` ma pasować do „KDR + Uzupełnienia”.
- **Ryzyko naprawy:** kod jest prosty, ale wynik przydziału zmieni się widocznie. Trzeba uprzedzić użytkowników i dodać test z wartością `OB.`.

#### TD-004. Osoby o tym samym imieniu i nazwisku są łączone
- **Lokalizacja:** `views/import_etat.py:106`, `:134`, `:271`, `views/import_apt.py:132`, `parsers/kompetencje.py:94`, `:154`, `parsers/struktura.py:123`.
- **Problem:** jedynym kluczem osoby jest para (nazwisko, imię).
- **Skutek (potwierdzony):** dwóch Janów Nowaków o różnych numerach i ocenach 10 oraz 50 daje jeden rekord z oceną 10. Bez ostrzeżenia znika jedna osoba i jej ocena. Nie wiadomo, czy to już się zdarza: numer ewidencyjny jest pusty u wszystkich 772 osób, więc nie da się tego wykryć.
- **Rozwiązanie:** od razu: ostrzeżenie w podglądzie o powtórzonej parze. Docelowo: numer ewidencyjny jako klucz, gdy jest w obu plikach. Najpierw ustalić, dlaczego jest pusty (brak w plikach czy zły nagłówek lub kolumna).
- **Ryzyko naprawy:** średnie, bo zmienia łączenie dwóch plików. Testy: dwie osoby o tych samych danych, brak numeru, numer tylko w jednym pliku.

#### TD-005. Część osób znika z wyników, a oceny APT nie są używane
- **Lokalizacja:** `views/przydzial.py:377`, `:441`, `:665-679`, `:705`, `:233-255`.
- **Problem:** lista nieprzydzielonych powstaje z osób pasujących do konkretnej zmiany. Kto nie pasuje do żadnej i nie dostanie miejsca w dogrywce, nie trafia nigdzie.
- **Skutek:**
  - wszyscy pracownicy APT (204) mają pustą grupę. W obecnym planie 56 dostaje miejsce, a **148 nie widać w ogóle**, ani w wynikach, ani w Excelu;
  - pracownik etatowy z nietypową literą zmiany (np. `X`) też znika bez śladu. Dziś takich osób nie ma;
  - APT są przydzielani bez ocen: tabele `OcenaAPT` i `KolumnaAPT` są puste. Tymczasem te same 204 osoby są też w tabeli `Pracownik` i mają tam 3268 ocen, których algorytm nie czyta;
  - gdy oceny APT się pojawią, ocena dla działu zostanie przypisana tylko do pierwszej pasującej czynności (`:249-252`, `break`).
- **Rozwiązanie:** na końcu algorytmu sprawdzić, że każda osoba jest w wyniku dokładnie raz, a brakujące dopisać do nieprzydzielonych z powodem „brak lub nieznana zmiana”. Decyzja biznesowa: czy użyć ocen APT z pliku kompetencji.
- **Ryzyko naprawy:** dopisanie brakujących osób jest bezpieczne. Użycie ocen APT zmieni wyniki. Test: suma osób na wejściu i wyjściu jest równa.

#### TD-006. Import planu po cichu gubi zapotrzebowanie
- **Lokalizacja:** `parsers/plan_dzienny.py:61-63`, `:85`, `:115`, `:136`, `views/import_plan.py:191-194`, `:229`.
- **Problem i skutek (potwierdzone):**
  - błąd formuły (`#REF!`, `#DIV/0!`) w kolumnie **godzinowej** staje się zerem bez ostrzeżenia, więc czynność nie dostaje ludzi. Ostrzeżenia obejmują tylko kolumny wolumenu, choć `INSTRUKCJA_OBSLUGI.md:99` obiecuje je dla godzin;
  - dwa wiersze tej samej czynności w dziale: podgląd zapowiada 72 rekordy, do bazy trafia 48, a potrzeba 7 osób z drugiego wiersza znika (`ignore_conflicts=True`);
  - brak arkusza „PLAN NEW”: program bez ostrzeżenia czyta aktywny arkusz;
  - brak lub błędna data: plan zapisuje się bez daty, a wtedy nieobecności nie są sprawdzane. Datę wymusza tylko przeglądarka.
- **Rozwiązanie:** ostrzegać o błędach w godzinach. Zdecydować, czy powtórzone wiersze sumować, czy odrzucać. Zły arkusz i brak daty traktować jako błąd. Usunąć `ignore_conflicts`, żeby konflikt był widoczny.
- **Ryzyko naprawy:** część dotychczas przyjmowanych plików może zacząć zgłaszać błędy. Testy parsera na małych plikach tworzonych w teście.

#### TD-007. Lista planów zwalnia z każdym planem
- **Lokalizacja:** `views/crud.py:215-224`.
- **Problem:** `annotate(Count(...))` razem z `select_related('przydzial')` dodaje cały JSON przydziału (ok. 144 KB) do `GROUP BY` na SQLite, dla każdego z 1872 wierszy planu. Lista nie ma też stronicowania.
- **Skutek (zmierzony na kopii):**

  | Liczba planów | Samo zapytanie dziś | Bez kolumny JSON |
  |---:|---:|---:|
  | 1 | 1137 ms | 2 ms |
  | 5 | 12 118 ms | 13 ms |

  Cała strona przy jednym planie otwiera się 1,8 s. Po kilkunastu planach będzie praktycznie nieużywalna.
- **Rozwiązanie:** `.defer('przydzial__dane')`, a później stronicowanie jak na liście pracowników. Szablon używa tylko daty przydziału.
- **Ryzyko naprawy:** bardzo małe. Test: strona zwraca 200 i poprawne liczby.

#### TD-008. XSS i brak potwierdzenia przy usuwaniu pracownika
- **Lokalizacja:** `templates/pracownicy/lista.html:196`.
- **Problem:** nazwisko z Excela trafia do kodu JS w atrybucie. Zamiana na encje HTML tu nie chroni, bo przeglądarka cofa ją przed wykonaniem skryptu.
  ```html
  onsubmit="return confirm('Usunąć {{ p.imie }} {{ p.nazwisko }}?')"
  ```
- **Skutek:** spreparowane nazwisko wykonuje kod w sesji osoby klikającej kosz (potwierdzono wygenerowany kod). Zwykłe nazwisko z apostrofem, np. O'Brien, psuje skrypt, więc formularz najpewniej wyśle się **bez pytania o potwierdzenie** (wniosek z kodu, nie sprawdzano w przeglądarce). Atak wymaga wgrania złośliwego pliku przez HR lub kierownika, stąd priorytet wysoki, a nie krytyczny.
- **Rozwiązanie:** filtr `escapejs` jak w `plany_lista.html:91` albo tekst w atrybucie `data-`.
- **Ryzyko naprawy:** minimalne. Test z apostrofem w nazwisku.

#### TD-009. Parsery i zapis importu prawie bez testów
- **Lokalizacja:** `parsers/kompetencje.py` (6%), `parsers/struktura.py` (6%), `parsers/pracownicy_apt.py` (6%), `parsers/plan_dzienny.py` (22%), `validators.py` (24%), `views/import_etat.py` (36%), `views/import_plan.py` (40%), `views/macierz.py` (18%).
- **Problem:** testy sprawdzają bezpieczeństwo importu i silnik, ale prawie nie czytają prawdziwych plików `.xlsx`.
- **Skutek:** TD-002, TD-004 i TD-006 przeszły niezauważone, a zmiana układu kolumn w Excelu wyjdzie dopiero u użytkownika.
- **Rozwiązanie:** po 3–5 testów na parser, z małymi skoroszytami tworzonymi w kodzie, oraz jeden test całej drogi: dwa pliki → import → plan → przydział. Bez prawdziwych danych osobowych.
- **Ryzyko naprawy:** żadne. To warunek bezpiecznej naprawy TD-002, TD-004 i TD-006.

#### TD-010. Brak kopii zapasowych
- **Lokalizacja:** brak skryptu, polecenia i opisu w repozytorium oraz w `DOKUMENTACJA.md`.
- **Problem:** baza to jeden plik SQLite, a każdy import pracowników kasuje ich i tworzy od nowa.
- **Skutek:** po błędnym imporcie lub awarii dysku jedynym ratunkiem są oryginalne pliki Excel. Historii przydziałów i notatek odtworzyć się nie da.
- **Rozwiązanie:** codzienna kopia bazy (`sqlite3 .backup`) poza serwerem i kopia tuż przed zatwierdzeniem importu. Opisać i raz przećwiczyć odtworzenie.
- **Ryzyko naprawy:** małe. Kopie zawierają dane osobowe, więc wymagają ochrony. Pewność średnia, bo kopie mogą istnieć poza repozytorium.

#### TD-011. Możliwa pętla przekierowań HTTPS na serwerze
- **Lokalizacja:** `config/settings.py:128-136`.
- **Problem:** przy `DEBUG=False` działa `SECURE_SSL_REDIRECT`, ale nie ma `SECURE_PROXY_SSL_HEADER`. Żądanie z nagłówkiem `X-Forwarded-Proto: https` nadal dostaje przekierowanie 301 (potwierdzone testem).
- **Skutek:** jeśli serwer kończy HTTPS na proxy, strona przekierowuje w kółko. Kuszącym „obejściem” jest wtedy `DEBUG=True` na produkcji. `plany.txt` wskazuje na PythonAnywhere. Nie sprawdzano, jak działa ten serwer.
- **Rozwiązanie:** ustawić `SECURE_PROXY_SSL_HEADER`, ale tylko gdy proxy zawsze samo ustawia ten nagłówek. Przed włączeniem HSTS z `preload` i subdomenami zacząć od krótkiego czasu (np. 1 godzina).
- **Ryzyko naprawy:** nagłówek ustawiony bez zaufanego proxy osłabia ochronę. Sprawdzić na środowisku docelowym.

### Średnie

#### TD-012. Historyczne wyniki zmieniają się po imporcie i zmianie konfiguracji
- **Lokalizacja:** `views/przydzial.py:876`, `:1079`, `:894`, `models.py` (`PrzydzialDzienny.dane`).
- **Problem:** wynik w JSON odwołuje się do numerów pracowników, a te po każdym imporcie są nowe. Litery zmian nie są zapisane w wyniku, strona i Excel biorą je z bieżącej konfiguracji.
- **Skutek (potwierdzony):** po ponownym imporcie okienka osób w starych planach nie pokazują kompetencji. Po zamianie liter A i C stary wynik wyświetla się z nowymi, czyli błędnymi literami, także w eksporcie. Nazwiska zostają w JSON po usunięciu pracownika, co ma znaczenie przy żądaniu usunięcia danych.
- **Rozwiązanie:** zapisywać w wyniku litery zmian i dane potrzebne w okienku. Ustalić, jak długo trzymać stare wyniki. Przenoszenie JSON do osobnych tabel nie jest dziś potrzebne.
- **Ryzyko naprawy:** stare wyniki muszą się nadal otwierać. Test ze starym formatem JSON.

#### TD-013. Dwie bardzo duże funkcje i zdublowana logika zmiany D
- **Lokalizacja:** `views/przydzial.py:119-738`, `:780-1064`. Powtórzenia: `:343-465` i `:475-586`, `:602-633` i `:650-682`, liczenie powodów w trzech miejscach.
- **Problem:** pobieranie danych, algorytm i budowa JSON są w jednej funkcji (620 linii). Zmiana D to osobna kopia logiki zmian I–III.
- **Skutek:** każdą poprawkę trzeba wprowadzić dwa razy. Przykład: `no_activities` jest powodem nieprzydzielenia, ale nie ma go w żadnym liczniku (`:451-455`, `:571-575`).
- **Rozwiązanie:** najpierw test porównujący cały wynik przed zmianą i po niej. Potem wydzielić: pobranie danych, `rozwiaz_zmiane_planu()` wspólne dla I–III i D oraz `zbuduj_nieprzydzielonych()`. Budowę danych okienek wynieść z widoku. Zwykłe funkcje wystarczą, bez nowych warstw.
- **Ryzyko naprawy:** największe w tym raporcie, bo zmienia najważniejszy kod. Robić po TD-003, TD-005, TD-014 i TD-015.

#### TD-014. Miejsca zmiany D liczone dwa razy
- **Lokalizacja:** `views/przydzial.py:343-357`, `:481-509`.
- **Problem:** czynności zmiany D nie są odejmowane od zmian I–III.
- **Skutek:** w obecnym planie „E-com total RBH” wymaga 2 osób, a dostaje 2 na zmianie I i 2 na zmianie D. Podsumowanie w Excelu zawyża zapotrzebowanie. Jednocześnie zmiana D ma tylko te 2 miejsca, więc 44 osoby widnieją tam jako nieprzydzielone.
- **Rozwiązanie:** potrzebna decyzja, czy brygada D pracuje zamiast zmian I–III, czy dodatkowo.
- **Ryzyko naprawy:** zmieni wyniki. Pewność średnia, bo może to być zamierzone.

#### TD-015. Jedna osoba może trafić na dwie zmiany
- **Lokalizacja:** `przydzial_flow.py:91`, `views/przydzial.py:366-376`.
- **Problem:** opis mówi, że `zmiana` ma pierwszeństwo przed `zmiana_grupa`, a kod używa zwykłego `or`.
- **Skutek (potwierdzony):** osoba ze zmianą `A` i grupą `B-1` dostaje pracę na obu zmianach. W obecnych danych takich osób nie ma, ale wystarczy literówka w Excelu.
- **Rozwiązanie:** gdy `zmiana` jest wypełniona, nie patrzeć na grupę. Sprzeczność zgłaszać przy imporcie.
- **Ryzyko naprawy:** małe. Jeden test jednostkowy.

#### TD-016. Testy zależą od `.env`, część sprawdza za mało
- **Lokalizacja:** `apps/konta/tests.py:38`, `:88`, `:120` i wywołania bez `secure=True` w tym pliku, `apps/pracownicy/tests.py:477`.
- **Problem i skutek:** z `DEBUG=False` nie przechodzi 8 z 48 testów, bo odpowiedzią jest przekierowanie na HTTPS. Testy „admin może usunąć” sprawdzają tylko, że kod nie jest 403, więc przejdą także wtedy, gdy nic nie zostanie usunięte.
- **Rozwiązanie:** dodać `secure=True` i sprawdzać stan bazy po usunięciu.
- **Ryzyko naprawy:** żadne.

#### TD-017. Nieaktualna instrukcja w aplikacji i dokumentacja
- **Lokalizacja:** `templates/base.html:270-416` (zwłaszcza `:355`, `:386`, `:393`), `DOKUMENTACJA.md:63`, `:1100-1101`, `CLAUDE.md:46`, `:160`.
- **Problem:** panel „Instrukcja obsługi” opisuje starą wersję: import CSV, rozpoznawanie przez Claude AI, moduł Raporty. Przy imporcie twierdzi, że dane istniejących osób „zostaną zaktualizowane”, a import kasuje całą listę. Dokumentacja m.in. podaje, że `hr_lub_kierownik` jest nieużywany, a chroni on większość widoków.
- **Skutek:** użytkownik może świadomie wgrać niepełny plik i stracić dane (TD-002).
- **Rozwiązanie:** zastąpić panel treścią z `INSTRUKCJA_OBSLUGI.md` (jest znacznie aktualniejsza) i utrzymywać jedno źródło. Poprawić wskazane miejsca w dokumentacji.
- **Ryzyko naprawy:** żadne dla działania programu.

#### TD-018. Wyjątki pokazywane użytkownikowi, ale nielogowane
- **Lokalizacja:** `views/import_etat.py:68`, `:115`, `:139`, `views/import_apt.py:80`, `:103`, `views/import_plan.py:81`, `:121`, `views/przydzial.py:759`. Brak `LOGGING` w `config/settings.py`.
- **Problem:** każdy błąd kończy się komunikatem `f'Błąd…: {exc}'`, bez zapisu śladu.
- **Skutek:** po zgłoszeniu „nie działa przydział” nie ma z czego ustalić przyczyny, a użytkownik widzi techniczny tekst. Po błędzie zapisu podgląd jest też kasowany, więc plik trzeba wgrać ponownie.
- **Rozwiązanie:** `logger.exception(...)` w tych miejscach, prosty komunikat dla użytkownika i podstawowa konfiguracja `LOGGING`.
- **Ryzyko naprawy:** nie zapisywać w logach danych osobowych.

#### TD-019. Porzucone podglądy z danymi osobowymi w `tmp/`
- **Lokalizacja:** `views/utils.py:18-21`, `management/commands/cleanup_tmp_imports.py`, katalog `tmp/`.
- **Problem:** sprzątanie działa tylko po ręcznym uruchomieniu lub z harmonogramu, którego nie ustawiono.
- **Skutek:** na dysku leży 5 plików z lipca 2026, cztery zawierają po ok. 770 osób.
- **Rozwiązanie:** usuwać stare pliki przy każdym nowym imporcie. Obecne skasować istniejącym poleceniem.
- **Ryzyko naprawy:** małe. Test z plikiem starym i świeżym.

#### TD-020. Formularz nie pokazuje zapisanych liter zmian
- **Lokalizacja:** `templates/pracownicy/import_plan_zmianowy.html:54-85`, `views/import_plan.py:42`.
- **Problem:** widok przekazuje `konfig_zmian`, a szablon go nie używa. Listy zawsze zaczynają się od „—”.
- **Skutek:** nie widać, która brygada jest przypisana do której zmiany, choć to zasada nr 1 przydziału.
- **Rozwiązanie:** zaznaczyć zapisaną wartość i przekazywać konfigurację także po błędzie pliku.
- **Ryzyko naprawy:** minimalne.

#### TD-021. Rozjazdy konfiguracji
- **Lokalizacja i skutek:**
  - `config/settings.py:108`: `STATICFILES_STORAGE` nie działa od Django 5.1. Kompresja i wersjonowanie plików są wyłączone (potwierdzone: aktywny jest zwykły `StaticFilesStorage`). Trzeba użyć `STORAGES`;
  - `config/settings.py:106`: pusty katalog `static/` nie jest w repozytorium, więc po sklonowaniu pojawia się ostrzeżenie `staticfiles.W004`;
  - `requirements.txt`: dokumentacja zapowiada PostgreSQL na produkcji, a nie ma sterownika `psycopg`. Z takim `DATABASE_URL` aplikacja nie startuje (potwierdzone);
  - `.env.example:5`: `DEBUG=False`, więc nowa osoba po skopiowaniu pliku jest przekierowana na HTTPS, którego serwer deweloperski nie obsługuje. `DOKUMENTACJA.md`, rozdział 12, pomija krok z utworzeniem `.env`.
- **Rozwiązanie:** poprawić wszystkie cztery miejsca. Osobne pliki ustawień dev/prod nie są potrzebne, `.env` wystarcza.
- **Ryzyko naprawy:** po włączeniu wersjonowania plików na serwerze konieczny jest `collectstatic`. Testy muszą używać zwykłego magazynu plików.

#### TD-022. Czynności wyszukiwane po samej nazwie
- **Lokalizacja:** `views/przydzial.py:192`, `:978`, `views/macierz.py:25`.
- **Problem:** `{a.nazwa: a.pk}` zakłada unikalną nazwę, a unikalna jest para (nazwa, dział). Wygrywa ostatni dział alfabetycznie.
- **Skutek:** oceny zapisane przy pozostałych działach zostaną pominięte. Dziś 5 nazw występuje w dwóch działach (2 z nich są w macierzy), ale żadna nie ma ocen, więc strat jeszcze nie ma.
- **Rozwiązanie:** mapować nazwę na zbiór numerów, jedną wspólną funkcją.
- **Ryzyko naprawy:** małe. Test: ta sama nazwa w dwóch działach z oceną w pierwszym.

#### TD-023. Brak CI i dwa środowiska wirtualne
- **Lokalizacja:** brak `.github/`, `CLAUDE.md:31` (opis problemu z `.venv` i wspólnym `myvenv`).
- **Skutek:** testy uruchamia się tylko ręcznie, a biblioteka zainstalowana w jednym środowisku nie istnieje w drugim. `CLAUDE.md` opisuje taki przypadek z `networkx`.
- **Rozwiązanie:** jeden przepływ GitHub Actions (`check`, `makemigrations --check`, testy, `pip-audit`). Używać tylko `.venv` projektu.
- **Ryzyko naprawy:** żadne. Zależne od TD-001 i TD-016.

### Niskie

#### TD-024. Martwy kod i nieużywane szablony
- **Lokalizacja:** `apps/pracownicy/forms.py` (cały), `management/commands/load_demo_pracownicy.py` (kończy się błędem), `apps/stanowiska/models.py:71` (kończy się błędem), `apps/konta/decorators.py:65`, `:68`, `apps/pracownicy/models.py:115`, `parsers/kompetencje.py:29`, `:114`, szablony `import.html`, `import_plan_{dzienny,nocny,poranny,popobudniowy}.html`, `konta/brak_profilu.html` (368 linii).
- **Skutek:** myli nową osobę. Stare szablony wspominają o AI, której już nie ma.
- **Rozwiązanie:** usunąć, historia zostaje w git. **Ryzyko:** małe, testy i otwarcie stron wystarczą.

#### TD-025. Ekrany obsady zawsze pokazują 0
- **Lokalizacja:** `apps/przydzialy/views.py:25-33`, `apps/stanowiska/views.py:22-23`, `:31-41`.
- **Skutek:** dashboard w menu wygląda na działający, a dane są na sztywno zerowe.
- **Rozwiązanie:** decyzja: ukryć w menu albo podłączyć. Podłączenie to osobne zadanie, bo stanowiska i czynności z planu nie mają wspólnego klucza. **Ryzyko:** małe przy ukryciu.

#### TD-026. Powtórzone stałe i funkcje pomocnicze
- **Lokalizacja:** `ZMIANA_NAZWA` (`views/przydzial.py:766`, `eksport_excel.py:30`), godziny zmian (`views/przydzial.py:844`, `parsers/plan_dzienny.py:27`), lista arkuszy (`views/crud.py:27`, `views/import_etat.py:166`, `parsers/struktura.py:23`), `_safe_str` i `_parse_date` (`parsers/kompetencje.py:51`, `:58`, `parsers/struktura.py:58`, `:63`), powtarzany kontekst w widokach importu.
- **Skutek:** przy zmianie łatwo pominąć jedno z miejsc.
- **Rozwiązanie:** jeden plik ze stałymi i jeden z funkcjami parserów, przy okazji innych zmian. **Ryzyko:** małe.

#### TD-027. Drobne błędy interfejsu
- **Lokalizacja i skutek:**
  - `templates/pracownicy/lista.html:34`, `views/crud.py:88`: zakładka „Inne” ma pusty filtr, więc pokazuje wszystkich (potwierdzone);
  - `templates/pracownicy/macierz_procesowa.html:255`: ocena 0–50 użyta jako procent, więc najlepszy wynik wypełnia pół paska;
  - `templates/base.html:223`: link do panelu admina widać przy roli `admin`, ale Django wpuszcza tam tylko konta z `is_staff`. Superużytkownik bez profilu z kolei linku nie widzi.
- **Rozwiązanie:** osobna wartość dla pustego arkusza, mnożenie oceny przez 2, warunek na `is_staff`. **Ryzyko:** minimalne.

## 5. Plan spłaty długu

### Szybkie wygrane (S, duży efekt)
1. TD-001: repozytorium prywatne, zmiana haseł. **Dzisiaj.**
2. TD-010: kopia bazy, zanim zacznie się zmieniać import.
3. TD-007: `.defer('przydzial__dane')`.
4. TD-008: `escapejs`.
5. TD-003: rozpoznawanie `OB.` (uprzedź użytkowników, że wyniki się zmienią).
6. TD-020 i TD-019.

### Przed dalszym rozwojem
1. TD-016, potem TD-023: testy niezależne od `.env` i automatyczne uruchamianie.
2. TD-009: testy parserów. Warunek dla kolejnych punktów.
3. TD-002, TD-006, TD-004: import, który nie gubi danych.
4. TD-005 i TD-015: każda osoba w wyniku dokładnie raz.
5. TD-011 i TD-021: przed najbliższym wdrożeniem.
6. TD-018 i TD-017.

### Większe refaktoryzacje
1. Decyzja w sprawie TD-014 i poprawka TD-022.
2. TD-012: pełny zapis wyniku. Przed podziałem funkcji, bo ustala format danych.
3. TD-013: podział `_wykonaj_przydzial`, potem `wyniki_przydzialu`. Wymaga testu porównującego cały wynik.
4. TD-024, TD-026, TD-027 przy okazji, TD-025 po decyzji.

### Dług, który warto zostawić
- **Wynik przydziału w JSON:** odczytywany zawsze w całości, jeden na plan. Osobne tabele dałyby mało przy tej skali.
- **Przydział liczony w trakcie żądania:** trwa ok. 1,1 s dla 568 etatowych i 78 czynności. Kolejka zadań byłaby przesadą.
- **Blokada logowania po nazwie konta (`axes.W006`):** ktoś może celowo zablokować cudze konto na 15 minut, ale liczenie po IP blokowałoby całe biuro.
- **54 zapytania w macierzy procesowej:** strona otwiera się w ok. 130 ms.
- **Wspólne notatki, które każdy może usunąć:** opisane jako świadoma decyzja.
- **Bootstrap z CDN i skrypty w szablonach:** wystarczające dla aplikacji wewnętrznej. Wrócić do tematu przy wdrażaniu CSP lub pracy bez internetu.
- **Ręczna lista wyjątków `_MANUAL_MAP`:** mała i zrozumiała.

## 6. Co jest zrobione dobrze

- **Silnik `przydzial_flow.py`:** oddzielony od bazy i widoków, 97% pokrycia, opisane uzasadnienie decyzji. Kolejność zasad jest zagwarantowana matematycznie.
- **Kontrola dostępu:** wszystkie widoki z danymi mają sprawdzanie roli, usuwanie pracowników i planów wymaga administratora i metody POST. Jest test przechodzący po liście adresów.
- **Import dwuetapowy z podglądem**, w jednej transakcji. Błąd w połowie nie niszczy danych.
- **Podgląd po UUID** sprawdzanym przed użyciem, więc nie da się sięgnąć poza `tmp/`.
- **Eksport Excel:** nie dotyka bazy i neutralizuje formuły z obcych danych.
- **Dane w okienkach** przez `json_script` i `esc()`.
- **Sekrety w `.env`**, niedostępne w bieżącej historii. Wersje pakietów przypięte, bez znanych podatności.
- **Lista pracowników:** 8 zapytań i ok. 60 ms dzięki stronicowaniu i `Prefetch`.

## 7. Ograniczenia audytu

**Jak sprawdzano:** analiza, testy i eksperymenty działały na kopii projektu i bazy poza repozytorium, w osobnych środowiskach. W projekcie powstał tylko ten plik.

**Czego nie sprawdzono:**
- serwera produkcyjnego: jego ustawień, wersji bazy, kopii zapasowych i harmonogramu (stąd średnia pewność TD-010 i TD-011);
- prawdziwych plików Excel, bo nie ma ich w projekcie. Eksperymenty użyły małych plików o tym samym układzie. Nie wiadomo, czy TD-004 i TD-006 już się zdarzyły;
- zachowania stron w przeglądarce, obciążenia wieloma użytkownikami i działania na PostgreSQL (problem TD-007 zmierzono na SQLite);
- zawartości plików w starych commitach na GitHubie, potwierdzono tylko ich dostępność.

**Narzędzia:** `uvx` nie jest zainstalowane, więc użyto osobnego venv. `pip-audit` zadziałał dopiero z certyfikatami systemu Windows. `radon` pominął trzy pliki `apps.py` ze znakiem BOM, bez znaczenia dla wyników.

**Pytania do Ciebie:**
1. Czy aplikacja działa już na PythonAnywhere z prawdziwymi danymi i z jakim `DEBUG`?
2. Czy import tylko jednego pliku pracowników jest komuś potrzebny?
3. Czy pliki Excel zawierają numer ewidencyjny i w której kolumnie?
4. Czy brygada D pracuje zamiast zmian I–III, czy dodatkowo? Czy `PR` ma pasować do „KDR + Uzupełnienia”?
5. Czy pracownicy APT mają mieć przypisane zmiany i czy użyć ich ocen z pliku kompetencji?
6. Czy dashboard obsady ma zostać, czy zniknąć z menu?
