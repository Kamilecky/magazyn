# System Magazynowy: instrukcja obsługi

Dla osób, które wgrywają pliki, uruchamiają przydział i sprawdzają wyniki. Opis techniczny jest w `DOKUMENTACJA.md`.

## Spis treści

1. [Logowanie i role](#1-logowanie-i-role)
2. [Poruszanie się po programie](#2-poruszanie-się-po-programie)
3. [Codzienna praca w skrócie](#3-codzienna-praca-w-skrócie)
4. [Import danych](#4-import-danych)
5. [Plany dzienne i przydział](#5-plany-dzienne-i-przydział)
6. [Wyniki przydziału](#6-wyniki-przydziału)
7. [Lista pracowników](#7-lista-pracowników)
8. [Macierz procesowa](#8-macierz-procesowa)
9. [Stanowiska i dashboard obsady](#9-stanowiska-i-dashboard-obsady)
10. [Dla administratora](#10-dla-administratora)
11. [Typowe problemy](#11-typowe-problemy)

---

## 1. Logowanie i role

Otwórz adres aplikacji (na komputerze programisty: `http://127.0.0.1:8000/`), wpisz login i hasło. Po zalogowaniu zobaczysz listę pracowników.

Po 5 błędnych hasłach konto jest blokowane na 15 minut. Wylogujesz się z menu pod swoją nazwą w prawym górnym rogu.

| Co można zrobić | HR | Kierownik | Administrator |
|---|:---:|:---:|:---:|
| Przeglądać dane i wyniki | ✔ | ✔ | ✔ |
| Importować pliki i uruchamiać przydział | ✔ | ✔ | ✔ |
| Pobierać wyniki do Excela | ✔ | ✔ | ✔ |
| Dodawać i usuwać notatki | ✔ | ✔ | ✔ |
| Usuwać pracowników i plany | | | ✔ |
| Dodawać, zmieniać i usuwać stanowiska | | | ✔ |

Konto bez roli nie widzi żadnych danych. Rolę nadaje administrator.

> Przyciski usuwania i edycji widzi każdy, ale działają tylko administratorowi. Pozostali zobaczą komunikat o braku dostępu.

---

## 2. Poruszanie się po programie

Menu jest po lewej stronie:

| Sekcja | Pozycja |
|---|---|
| Pracownicy | Lista pracowników |
| Plany dzienne | Lista planów dziennych |
| Workflow | Workflow dodawania danych |
| Stanowiska | Lista stanowisk |
| Przydziały | Dashboard obsady |
| Administracja | Panel admina (tylko rola Administrator) |
| Pomoc | Instrukcja obsługi, Notatki, Zabezpieczenia |

- **Zwiń** na górze menu zostawia same ikony.
- **Słońce / księżyc** w prawym górnym rogu przełącza tryb jasny i ciemny.
- **Notatki** są wspólne. Każdy użytkownik z rolą widzi wszystkie i może usunąć każdą, także cudzą.

Program zapamiętuje w przeglądarce zwinięcie menu i wybrany tryb.

---

## 3. Codzienna praca w skrócie

Kliknij **Workflow dodawania danych**. Program przeprowadzi Cię przez cztery kroki:

1. **Pracownicy etatowi**: wgranie dwóch plików, kompetencji i struktury.
2. **Pracownicy APT**: wgranie listy osób z agencji.
3. **Macierz kompetencji**: sprawdzenie, czy oceny się wczytały, i przycisk **Dalej: Plan dzienny**.
4. **Plan dzienny**: wybór daty i wgranie planu.

Potem na liście planów kliknij **Przypisz pracowników**. Otworzą się wyniki.

Każdy import ma dwa etapy. **Parsuj i podejrzyj** tylko pokazuje, co jest w pliku. Dane zmieniają się dopiero po kliknięciu **Zatwierdź**.

---

## 4. Import danych

Program przyjmuje wyłącznie pliki `.xlsx`, standardowo do 10 MB.

### 4.1 Pracownicy etatowi

Gdzie: **Workflow**, krok 1, albo przycisk **Import pracowników** na liście pracowników.

Potrzebne są **zawsze oba pliki**:

| Plik | Co z niego bierzemy |
|---|---|
| `KOMPETENCJE_PRACOWNIKÓW_ACT_NEW.xlsx` | oceny od 0 do 50 i kod departamentu |
| `Struktura___Grafik___Absencje_NEW.xlsx` | dział, zmianę, grupę zmianową i nieobecności |

1. Wybierz oba pliki i kliknij **Parsuj i podejrzyj**.
2. Porównaj nowe liczby z podpisem „teraz w bazie” i przeczytaj ostrzeżenia.
3. Jeśli wszystko się zgadza, kliknij **Zatwierdź — zastąp wszystkich pracowników**.

> **Uwaga:** zatwierdzenie usuwa całą dotychczasową listę i zapisuje nową. Tego nie da się cofnąć.

**Co oznaczają ostrzeżenia**

| Ostrzeżenie | Co zrobić |
|---|---|
| Liczba pracowników lub kompetencji spadnie | Sprawdź, czy plik jest pełny i aktualny |
| Nie ma żadnych absencji | Bez nich wszyscy będą uznani za obecnych. Sprawdź kolumny z datami |
| Brak w pliku struktury | Te osoby nie będą mieć działu, zmiany ani nieobecności |
| Bez żadnej oceny | Osoby są w strukturze, ale nie mają ocen w pliku kompetencji |
| Nieznany kod departamentu | Popraw kod w Excelu. Znane to IN, OB, FF, ZW, PR i APT |
| Ta osoba występuje kilka razy | Sprawdź, czy to różne osoby, czy powtórzony wiersz |
| Wpis w dwóch arkuszach połączono | Jeśli to dwie osoby, uzupełnij numery ewidencyjne |

**Osoby o tym samym imieniu i nazwisku** są zapisywane osobno. Program łączy ich dane z obu plików po numerze ewidencyjnym, a gdy go brakuje, po dacie zatrudnienia, zmianie i dziale. Bez numeru może się pomylić, dlatego warto go uzupełnić w Excelu.

### 4.2 Pracownicy APT (z agencji)

Gdzie: **Workflow**, krok 2.

1. W sekcji **Mapowanie kolumn** wpisz, jaki dział oznacza każda z kolumn 1–14, i kliknij **Zapisz mapowanie**. Wystarczy zrobić to raz. Bez mapowania oceny APT nie wpływają na przydział.
2. Wybierz plik `PracownicyAPT_list_ver_02_NEW.xlsx` i kliknij **Parsuj i podejrzyj**.
3. Sprawdź podgląd i kliknij **Zatwierdź — zastąp wszystkich pracowników APT**.

Nowe osoby są dodawane, obecne aktualizowane, a osoby, których nie ma w pliku, usuwane.

Listę osób z agencji otworzysz przyciskiem **Pracownicy APT** na tym samym ekranie.

### 4.3 Plan dzienny

Gdzie: **Workflow**, krok 4, albo przycisk **Import planu zmianowego** na liście planów.

1. **Litery zmian:** wskaż, która brygada (A, B, C) pracuje na zmianie I, II i III, i kliknij **Zapisz konfigurację**. Ustawienie obowiązuje aż do następnej zmiany.
   > Listy wyboru pokazują litery zapisane teraz. Jeśli się zgadzają, przejdź do następnego punktu.
2. **Data planu:** wybierz dzień, którego dotyczy plan. Na jej podstawie program sprawdza nieobecności.
3. Wybierz plik `Plan_dzienny_NEW.xlsx` i kliknij **Parsuj i podejrzyj**.
4. Sprawdź podgląd i kliknij **Zatwierdź i zapisz do bazy**.

**Ostrzeżenie „Błąd formuły w liczbie osób”** oznacza, że w Excelu jest np. `#REF!`, a program policzy w tych godzinach 0 osób. Popraw formułę i wgraj plik jeszcze raz. W przeciwnym razie czynność dostanie za mało ludzi.

**Na co uważać**, bo program o tym nie ostrzega:
- gdy ta sama czynność występuje w dziale dwa razy, zapisywany jest tylko pierwszy wiersz;
- gdy nie ma arkusza „PLAN NEW”, czytany jest ten, który był otwarty przy zapisie pliku.

---

## 5. Plany dzienne i przydział

Gdzie: **Lista planów dziennych**. Każdy plan ma kartę z nazwą pliku, datą, liczbą czynności i przyciskami:

| Przycisk | Działanie |
|---|---|
| **Przypisz pracowników** | pierwszy przydział dla planu |
| **Wyniki przydziału** | otwiera zapisany wynik |
| zielona ikona Excela | pobiera wynik jako plik |
| strzałka w kółku | liczy od nowa i nadpisuje poprzedni wynik |
| **Usuń plan** | usuwa plan i jego wynik (tylko administrator) |

Po nowym imporcie pracowników albo zmianie liter zmian **przelicz przydział ponownie**. Zapisany wynik sam się nie zaktualizuje.

### Jak program wybiera osoby

Liczba miejsc to największa liczba osób potrzebna w jednej godzinie zmiany, zaokrąglona w górę. Program najpierw stara się obsadzić jak najwięcej miejsc, a osoby wybiera według trzech zasad. Wcześniejsza zawsze jest ważniejsza:

1. **Zmiana.** Osoba z brygady A pracuje tylko na zmianie brygady A. Od tej zasady nie ma odstępstw.
2. **Dział.** Najpierw osoby z pasującego działu lub departamentu. Osoba z innego działu dostaje miejsce tylko wtedy, gdy inaczej zostałoby puste.
3. **Ocena.** Spośród nich wygrywa wyższa ocena w podobnych czynnościach.

Dodatkowo:
- **Etatowi mają pierwszeństwo przed APT**, nawet gdy osoba z agencji ma wyższą ocenę.
- **Nieobecni** w dniu planu są pomijani. Plan bez daty traktuje wszystkich jako obecnych.
- **Osoby bez wpisanej zmiany** wypełniają miejsca, które zostały na zmianach I–III.
- **APT bez miejsca na swojej zmianie** mogą trafić na inną zmianę I–III.
- **Zmiana D** obejmuje prace Prasa/KDR i jest liczona osobno, po zmianach I–III. Jej czynności są liczone także na zmianach I–III, więc ta sama praca może dostać obsadę dwa razy.

---

## 6. Wyniki przydziału

### Góra strony

- **Pobierz Excel**, **Przelicz ponownie** i powrót do planów.
- **Nazwy działów do sprawdzenia** pojawiają się, gdy dwie nazwy są podobne, ale program nie ma pewności, że to ten sam dział. Kliknij, aby rozwinąć listę.
- **Karty zmian** pokazują liczbę przypisanych osób i osób bez aktywności.

Zakładki **Zm. 1**, **Zm. 2**, **Zm. 3** i **Zm. D** zawierają szczegóły. Zielona liczba to osoby przypisane. Zakładka **Zm. D** jest widoczna tylko wtedy, gdy są pracownicy z brygady D, a **Bez zmiany**, gdy ktoś z pustą lub nieznaną literą zmiany nie dostał miejsca. Szara liczba przy niej to liczba takich osób.

### Czynność

- Liczba `3 / 4` oznacza 3 przydzielone osoby na 4 potrzebne. Zielony nagłówek to komplet, żółty z wykrzyknikiem to braki.
- W tabeli **Plan** to potrzeba w danej godzinie, a **Fakt** to liczba przydzielonych osób. Czerwone pole oznacza za mało ludzi.
- Kolor grupy: A zielony, B niebieski, C czerwony, D fioletowy. Osoby z agencji mają żółtą etykietę **APT**.

Kliknij, aby zobaczyć szczegóły:

| Kliknij w | Zobaczysz |
|---|---|
| nazwę czynności | podobne czynności oraz przydzielone osoby z oceną |
| nazwę działu | grupy prac w tym dziale |
| osobę | jej najlepsze kompetencje i miejsca w rankingach |

### Osoby bez przypisanej aktywności

| Kolor | Powód |
|---|---|
| Czerwony, `(N)` | nieobecność w dniu planu |
| Pomarańczowy | osoba pasuje, ale miejsca są już zajęte |
| Szary | żadna czynność na tej zmianie nie pasuje albo brakuje prawidłowej litery zmiany |

Osoby z agencji są w osobnej grupie, na żółto. Powód zobaczysz po najechaniu myszą.

> Pomarańczowy nie oznacza błędu. Po prostu plan potrzebuje mniej osób, niż jest dostępnych.

### Plik Excel

| Arkusz | Zawartość |
|---|---|
| Podsumowanie | potrzeby, obsada i braki na każdej zmianie |
| Przydział | jeden wiersz na przydzieloną osobę. Kolumna **Dział zgodny** = NIE wskazuje osoby spoza działu |
| Obsadzenie | jeden wiersz na czynność, z brakami i nazwiskami |
| Nieprzydzieleni | osoby bez miejsca i powód |
| Ostrzeżenia | podobne nazwy działów, tylko gdy takie są |

---

## 7. Lista pracowników

Pokazuje osoby z importu pracowników, po 50 na stronie. Są tu także osoby z agencji, jeśli były w pliku kompetencji.

- Najedź na **Dział**, aby zobaczyć cztery najlepsze kompetencje.
- Kliknij liczbę w kolumnie **Komp.**, aby zobaczyć wszystkie.
- Kolumna **Absencje** pokazuje trzy pierwsze daty i liczbę pozostałych.

**Filtry** można łączyć:
- zakładki IN, IB, OB, FF, ZW, PR oznaczają arkusz w pliku struktury;
- pole wyszukiwania szuka po imieniu lub nazwisku;
- **Tylko z absencjami** pokazuje osoby z dowolną nieobecnością, a nie tylko dzisiejszą;
- **Etat** i **APT** zawężają listę do jednej grupy. Oba naraz lub żaden oznaczają wszystkich;
- pola pod nagłówkami filtrują pojedyncze kolumny.

**Wyczyść filtr** usuwa wszystkie filtry.

Zakładka **Inne** pokazuje osoby, których nie ma w pliku struktury.

**Wyczyść wszystkich** i kosz przy osobie usuwają dane na stałe (tylko administrator).

---

## 8. Macierz procesowa

Gdzie: **Workflow**, krok 3. Adres: `/pracownicy/macierz-procesowa/`.

- **Ranking pracowników:** kliknij grupę prac, aby zobaczyć do 8 osób z najwyższą średnią oceną (skala 0–50). Kieruj się liczbą, bo niebieski pasek nawet przy najwyższej ocenie wypełnia się tylko do połowy.
- **Mapowanie:** pokazuje, które czynności z macierzy istnieją w bazie. Czerwone nie zostały znalezione.

---

## 9. Stanowiska i dashboard obsady

**Lista stanowisk** to katalog z wymaganiami fizycznymi: siłą, dźwiganiem, chodzeniem i warunkami pracy. Zmienia go administrator.

> **Obsada stanowisk zawsze pokazuje 0.** Ten katalog i **Dashboard obsady** nie są jeszcze połączone z przydziałem. Prawdziwą obsadę znajdziesz w wynikach przydziału.

---

## 10. Dla administratora

**Nowe konto:** otwórz **Panel admina** (`/admin/`), dodaj użytkownika, a potem w sekcji **Profile** utwórz mu profil z rolą. Bez profilu użytkownik nie zobaczy danych.

Rola Administrator w profilu i dostęp do panelu `/admin/` to dwa osobne ustawienia. Aby ktoś wszedł do panelu, zaznacz mu na koncie także **W zespole** i nadaj uprawnienia albo status superużytkownika.

**Zablokowane konto** odblokuje się po 15 minutach. Szybciej zrobisz to, usuwając wpis w panelu admina, w sekcji Axes → Próby dostępu.

**Kopia zapasowa:** program nie tworzy jej sam. Skopiuj bazę przed każdym importem pracowników.

---

## 11. Typowe problemy

| Problem | Przyczyna i rozwiązanie |
|---|---|
| „Wybierz oba pliki” | Import pracowników wymaga pliku kompetencji i pliku struktury naraz |
| „Nie znaleziono żadnych ocen” albo „nie znaleziono pracowników” | Wgrano zły plik lub zamieniono pliki miejscami, albo zmienił się układ arkusza |
| „Sesja importu wygasła” | Podgląd został już użyty lub usunięty. Wgraj pliki ponownie |
| „Twoje konto nie ma jeszcze roli” | Poproś administratora o nadanie roli |
| Nieobecna osoba dostała pracę | Sprawdź datę planu na jego karcie i nieobecności na liście pracowników, a potem przelicz ponownie |
| Ludzie są na złej zmianie | Sprawdź litery na stronie wyników, zapisz właściwe (punkt 4.3) i przelicz ponownie |
| Stary wynik pokazuje inne litery zmian | Strona i Excel używają liter ustawionych teraz, a nie z dnia przydziału |
| W starym wyniku osoby nie mają kompetencji w okienku | Po wyniku był nowy import pracowników. Przelicz przydział ponownie |
| Osoba jest w zakładce **Bez zmiany** z opisem „brak lub nieznana litera zmiany” | Uzupełnij w Excelu zmianę (A, B, C lub D), a u osób z agencji grupę, np. `A-1`. Potem wgraj plik i przelicz ponownie |
| Kogoś nie ma nigdzie w starym wyniku | Starsze wyniki nie pokazywały osób bez znanej zmiany. Przelicz przydział ponownie |
| Plik się nie wgrywa | Zapisz go jako `.xlsx` i sprawdź rozmiar. Układ arkuszy opisuje `DOKUMENTACJA.md`, sekcja 13 |

---

*Stan na 2027-01-01, wersja 2.7*
