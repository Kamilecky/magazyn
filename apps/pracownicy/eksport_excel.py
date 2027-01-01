# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 8 z 9: raport Excel
# ------------------------------------------------------------------------------
# Co robi: zamienia gotowy wynik przydziału w plik Excel do pobrania.
# Po co: kierownik może wynik filtrować, wydrukować i przesłać dalej bez aplikacji.
# Jak jest zbudowany: jedna funkcja _arkusz_... tworzy jedną zakładkę pliku, a funkcja
# buduj_skoroszyt na końcu składa je w całość. Ten kod niczego nie liczy od nowa.
# ==============================================================================

"""Eksport wyniku przydziału (`PrzydzialDzienny.dane`) do przejrzystego pliku Excel.

Arkusze:
- Podsumowanie     — liczby per zmiana (wymagane / przydzielone / braki / nieprzydzieleni)
- Przydział        — płaska lista: jeden wiersz = jeden przydzielony pracownik (z filtrem)
- Obsadzenie       — jeden wiersz = jedna aktywność, z brakami i statusem
- Nieprzydzieleni  — pracownicy bez aktywności z czytelnym powodem
- Ostrzeżenia      — tylko gdy crosswalk działów zgłosił pary do ręcznej weryfikacji

Moduł nie dotyka bazy danych — operuje wyłącznie na JSON-ie z `PrzydzialDzienny.dane`,
więc da się go testować bez fixture'ów.
"""
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .przydzial_flow import WYNIK_MAX

# Etykiety zmian (spójne z ZMIANA_NAZWA w views/przydzial.py)
ZMIANA_NAZWA = {
    0: 'Bez przypisanej zmiany',
    1: 'Zmiana I (6–13)',
    2: 'Zmiana II (14–21)',
    3: 'Zmiana III (22–5)',
    4: 'Zmiana D (PRASA/KDR)',
}

# Czytelne opisy powodów nieprzydzielenia (klucz `powod` w fillers)
POWOD_OPIS = {
    'nieobecny': 'Nieobecny',
    'capacity': 'Pasuje, ale brak wolnych miejsc',
    'no_match': 'Brak pasującej aktywności',
    'no_activities': 'Brak aktywności na tej zmianie',
    'no_shift': 'Brak lub nieznana litera zmiany',
}

# ── Style ─────────────────────────────────────────────────────────────────────

_HEADER_FILL = PatternFill('solid', fgColor='1F4E78')
_HEADER_FONT = Font(bold=True, color='FFFFFF')
_TITLE_FONT = Font(bold=True, size=14, color='1F4E78')
_BOLD = Font(bold=True)
_SHIFT_FILL = PatternFill('solid', fgColor='DDEBF7')
_OK_FILL = PatternFill('solid', fgColor='E2EFDA')
_BAD_FILL = PatternFill('solid', fgColor='FCE4D6')
_WARN_FILL = PatternFill('solid', fgColor='FFF2CC')
_APT_FILL = PatternFill('solid', fgColor='FEFCE8')
_OK_FONT = Font(bold=True, color='375623')
_BAD_FONT = Font(bold=True, color='C00000')
_THIN = Side(style='thin', color='BFBFBF')
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_CENTER = Alignment(horizontal='center', vertical='center')
_WRAP = Alignment(wrap_text=True, vertical='top')


# Nazwa zmiany z literą grupy (np. "Zmiana I (6–13) [A]")
def _nazwa_zmiany(zmiana_int: int, litera_map: dict) -> str:
    nazwa = ZMIANA_NAZWA.get(zmiana_int, f'Zmiana {zmiana_int}')
    lit = litera_map.get(zmiana_int)
    return f'{nazwa} [{lit}]' if lit else nazwa


# Zwraca klucze zmian w kolejności wyświetlania: 1, 2, 3, 4, a "0" na końcu
def _zmiany_kolejno(dane: dict) -> list[str]:
    klucze = [k for k in dane if k.isdigit()]
    return sorted(klucze, key=lambda k: (k == '0', int(k)))


# Aktywności zmiany (bez `__fillers__`) posortowane po dziale i nazwie
def _aktywnosci(akt_dict: dict) -> list[dict]:
    akts = [v for k, v in akt_dict.items() if k != '__fillers__']
    return sorted(akts, key=lambda a: ((a.get('dzial') or '').lower(), a.get('nazwa', '').lower()))


# Wpisuje wiersz nagłówka tabeli, zamraża go i włącza autofiltr
def _naglowek(ws, row: int, kolumny: list[tuple[str, int]]) -> None:
    for col, (tytul, szer) in enumerate(kolumny, 1):
        c = ws.cell(row=row, column=col, value=tytul)
        c.fill, c.font, c.border = _HEADER_FILL, _HEADER_FONT, _BORDER
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = szer
    ws.row_dimensions[row].height = 30
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


# Domyka tabelę: obramowanie danych + autofiltr na całym zakresie
def _zamknij_tabele(ws, header_row: int, n_cols: int) -> None:
    last = ws.max_row
    for r in ws.iter_rows(min_row=header_row + 1, max_row=last, max_col=n_cols):
        for c in r:
            c.border = _BORDER
    ws.auto_filter.ref = f'A{header_row}:{get_column_letter(n_cols)}{max(last, header_row)}'


# ── Arkusze ──────────────────────────────────────────────────────────────────

# Arkusz "Podsumowanie": nagłówek planu + tabela per zmiana + suma
def _arkusz_podsumowanie(ws, plan, dane: dict, litera_map: dict, wygenerowano) -> None:
    ws.title = 'Podsumowanie'
    ws['A1'] = 'Wyniki przydziału pracowników'
    ws['A1'].font = _TITLE_FONT
    meta = [
        ('Plan', plan.nazwa_pliku),
        ('Data planu', plan.data_planu.strftime('%d.%m.%Y') if plan.data_planu else '—'),
        ('Przydział wygenerowano', wygenerowano.strftime('%d.%m.%Y %H:%M') if wygenerowano else '—'),
    ]
    for i, (k, v) in enumerate(meta, 3):
        ws.cell(row=i, column=1, value=k).font = _BOLD
        ws.cell(row=i, column=2, value=v)

    header_row = 7
    kolumny = [
        ('Zmiana', 30), ('Aktywności', 12), ('Wymagane osoby', 12), ('Przydzieleni', 12),
        ('Obsadzenie', 12), ('Braki (osoby)', 12), ('Aktywności niepełne', 13),
        ('Nieprzydzieleni', 14), ('w tym nieobecni', 13),
    ]
    _naglowek(ws, header_row, kolumny)
    ws.freeze_panes = None  # na podsumowaniu zamrażanie tylko przeszkadza

    row = header_row + 1
    first_data = row
    for zk in _zmiany_kolejno(dane):
        akt_dict = dane[zk]
        akts = _aktywnosci(akt_dict)
        fillers = (akt_dict.get('__fillers__') or {}).get('pracownicy', [])
        wymagane = sum(a.get('wymagana', 0) for a in akts)
        przydz = sum(len(a.get('pracownicy', [])) for a in akts)
        braki = sum(max(a.get('wymagana', 0) - len(a.get('pracownicy', [])), 0) for a in akts)
        niepelne = sum(1 for a in akts if len(a.get('pracownicy', [])) < a.get('wymagana', 0))
        wartosci = [
            _nazwa_zmiany(int(zk), litera_map), len(akts), wymagane, przydz,
            f'=IF(C{row}=0,"—",D{row}/C{row})', braki, niepelne,
            len(fillers), sum(1 for f in fillers if f.get('nieobecny')),
        ]
        for col, v in enumerate(wartosci, 1):
            c = ws.cell(row=row, column=col, value=v)
            if col > 1:
                c.alignment = _CENTER
        ws.cell(row=row, column=5).number_format = '0%'
        row += 1

    # Wiersz sumy — formuły, żeby arkusz pozostał spójny po ręcznych poprawkach
    last_data = row - 1
    ws.cell(row=row, column=1, value='RAZEM')
    for col in (2, 3, 4, 6, 7, 8, 9):
        L = get_column_letter(col)
        ws.cell(row=row, column=col, value=f'=SUM({L}{first_data}:{L}{last_data})')
    ws.cell(row=row, column=5, value=f'=IF(C{row}=0,"—",D{row}/C{row})').number_format = '0%'
    for col in range(1, len(kolumny) + 1):
        c = ws.cell(row=row, column=col)
        c.font, c.fill = _BOLD, _SHIFT_FILL
        if col > 1:
            c.alignment = _CENTER
    _zamknij_tabele(ws, header_row, len(kolumny))
    ws.auto_filter.ref = None

    # Kolorowanie obsadzenia: <100% na czerwono, 100% na zielono
    rng = f'E{first_data}:E{row}'
    ws.conditional_formatting.add(rng, CellIsRule(operator='lessThan', formula=['1'],
                                                  fill=_BAD_FILL, font=_BAD_FONT))
    ws.conditional_formatting.add(rng, CellIsRule(operator='greaterThanOrEqual', formula=['1'],
                                                  fill=_OK_FILL, font=_OK_FONT))
    ws.cell(row=row + 2, column=1,
            value='Szczegóły: arkusze „Przydział", „Obsadzenie" i „Nieprzydzieleni" '
                  '(każdy z filtrem w nagłówku).').font = Font(italic=True, color='808080')


# Arkusz "Przydział": jeden wiersz na przydzielonego pracownika
def _arkusz_przydzial(ws, dane: dict, litera_map: dict) -> None:
    ws.title = 'Przydział'
    # Nagłówki kolumn i ich szerokość w Excelu
    kolumny = [
        ('Zmiana', 24), ('Dział', 22), ('Aktywność', 34), ('Nazwisko', 18), ('Imię', 14),
        ('Typ', 8), ('Grupa zmianowa', 10), (f'Kompetencja (0–{WYNIK_MAX})', 12),
        ('Dział zgodny', 10), ('Podobieństwo działu', 12),
    ]
    _naglowek(ws, 1, kolumny)
    row = 2
    # Zmiana po zmianie, czynność po czynności, osoba po osobie
    for zk in _zmiany_kolejno(dane):
        # „0” to osoby bez zmiany. Nie mają przydziału, są w arkuszu „Nieprzydzieleni”
        if zk == '0':
            continue
        zmiana = _nazwa_zmiany(int(zk), litera_map)
        for akt in _aktywnosci(dane[zk]):
            for p in akt.get('pracownicy', []):
                apt = bool(p.get('apt'))
                # Starsze wyniki nie mają tej informacji, wtedy komórka zostaje pusta
                dzial_ok = p.get('dzial_ok')
                wartosci = [
                    zmiana, akt.get('dzial') or '(bez działu)', akt.get('nazwa', ''),
                    p.get('nazwisko', ''), p.get('imie', ''),
                    'APT' if apt else 'Etat', p.get('zmiana_grupa') or '',
                    p.get('wynik'),
                    '' if dzial_ok is None else ('TAK' if dzial_ok else 'NIE'),
                    p.get('fuzzy_score'),
                ]
                # Wpisz wartości do wiersza. Agencyjni (APT) dostają osobny kolor tła
                for col, v in enumerate(wartosci, 1):
                    c = ws.cell(row=row, column=col, value=v)
                    if col >= 6:
                        c.alignment = _CENTER
                    if apt:
                        c.fill = _APT_FILL
                # Zaokrąglenia: kompetencja do 0,1, podobieństwo działu do 0,01
                ws.cell(row=row, column=8).number_format = '0.0'
                ws.cell(row=row, column=10).number_format = '0.00'
                # Osobę skierowaną do obcego działu wyróżnia czerwone „NIE”
                if dzial_ok is False:
                    ws.cell(row=row, column=9).font = _BAD_FONT
                row += 1
    _zamknij_tabele(ws, 1, len(kolumny))
    if row > 2:
        # Kompetencja: skala kolorów (niska → czerwona, wysoka → zielona)
        ws.conditional_formatting.add(
            f'H2:H{row - 1}',
            ColorScaleRule(start_type='num', start_value=0, start_color='F8696B',
                           mid_type='num', mid_value=WYNIK_MAX / 2, mid_color='FFEB84',
                           end_type='num', end_value=WYNIK_MAX, end_color='63BE7B'),
        )


# Arkusz "Obsadzenie": jeden wiersz na aktywność z brakami i statusem
def _arkusz_obsadzenie(ws, dane: dict, litera_map: dict) -> None:
    ws.title = 'Obsadzenie'
    # Nagłówki kolumn i ich szerokość w Excelu
    kolumny = [
        ('Zmiana', 24), ('Dział', 22), ('Aktywność', 34), ('Wymagane', 10),
        ('Przydzieleni', 11), ('w tym APT', 9), ('Brak', 8), ('Status', 12),
        ('Śr. kompetencja', 11), ('Przydzieleni pracownicy', 60),
    ]
    _naglowek(ws, 1, kolumny)
    row = 2
    for zk in _zmiany_kolejno(dane):
        if zk == '0':
            continue
        zmiana = _nazwa_zmiany(int(zk), litera_map)
        for akt in _aktywnosci(dane[zk]):
            prac = akt.get('pracownicy', [])
            wymagana = akt.get('wymagana', 0)
            # Ilu osób brakuje. Nadwyżka nie daje liczby ujemnej, tylko 0
            brak = max(wymagana - len(prac), 0)
            # Średnia liczy tylko osoby z oceną, bo brak oceny to nie zero
            wyniki = [p['wynik'] for p in prac if p.get('wynik') is not None]
            wartosci = [
                zmiana, akt.get('dzial') or '(bez działu)', akt.get('nazwa', ''),
                wymagana, len(prac), sum(1 for p in prac if p.get('apt')), brak,
                'Kompletna' if brak == 0 else 'Niepełna',
                round(sum(wyniki) / len(wyniki), 1) if wyniki else None,
                ', '.join(f"{p.get('nazwisko', '')} {p.get('imie', '')}".strip() for p in prac),
            ]
            # Wpisz wartości do wiersza, liczby wyśrodkowane
            for col, v in enumerate(wartosci, 1):
                c = ws.cell(row=row, column=col, value=v)
                if 4 <= col <= 9:
                    c.alignment = _CENTER
            ws.cell(row=row, column=9).number_format = '0.0'
            ws.cell(row=row, column=10).alignment = _WRAP
            # Status na zielono (komplet) albo na czerwono (brakuje ludzi)
            status = ws.cell(row=row, column=8)
            status.fill, status.font = (_OK_FILL, _OK_FONT) if brak == 0 else (_BAD_FILL, _BAD_FONT)
            if brak:
                ws.cell(row=row, column=7).font = _BAD_FONT
            row += 1
    _zamknij_tabele(ws, 1, len(kolumny))


# Arkusz "Nieprzydzieleni": fillers ze wszystkich zmian z czytelnym powodem
def _arkusz_nieprzydzieleni(ws, dane: dict, litera_map: dict) -> None:
    ws.title = 'Nieprzydzieleni'
    # Nagłówki kolumn i ich szerokość w Excelu
    kolumny = [
        ('Zmiana', 24), ('Nazwisko', 18), ('Imię', 14), ('Typ', 8),
        ('Grupa zmianowa', 10), ('Sektor', 10), ('Powód', 34),
    ]
    _naglowek(ws, 1, kolumny)
    row = 2
    # Tu uwzględniamy też „0”, czyli osoby bez przypisanej zmiany
    for zk in _zmiany_kolejno(dane):
        fillers = (dane[zk].get('__fillers__') or {}).get('pracownicy', [])
        zmiana = _nazwa_zmiany(int(zk), litera_map)
        for f in sorted(fillers, key=lambda w: (w.get('nazwisko', ''), w.get('imie', ''))):
            # Nieobecność jest ważniejsza niż każdy inny powód
            powod = 'nieobecny' if f.get('nieobecny') else f.get('powod', '')
            wartosci = [
                zmiana, f.get('nazwisko', ''), f.get('imie', ''),
                'APT' if f.get('apt') else 'Etat', f.get('zmiana_grupa') or '',
                f.get('sektor') or '', POWOD_OPIS.get(powod, powod),
            ]
            for col, v in enumerate(wartosci, 1):
                c = ws.cell(row=row, column=col, value=v)
                if 4 <= col <= 6:
                    c.alignment = _CENTER
            # Kolor powodu: żółty to nieobecność, pomarańczowy to brak wolnych miejsc
            if powod == 'nieobecny':
                ws.cell(row=row, column=7).fill = _WARN_FILL
            elif powod == 'capacity':
                ws.cell(row=row, column=7).fill = _BAD_FILL
            row += 1
    _zamknij_tabele(ws, 1, len(kolumny))


# Arkusz "Ostrzeżenia": pary działów z crosswalku do ręcznej weryfikacji
def _arkusz_ostrzezenia(ws, ostrzezenia: list[str]) -> None:
    ws.title = 'Ostrzeżenia'
    _naglowek(ws, 1, [('Ostrzeżenie (dopasowanie działów do weryfikacji)', 110)])
    for i, txt in enumerate(ostrzezenia, 2):
        c = ws.cell(row=i, column=1, value=txt)
        c.fill, c.alignment, c.border = _WARN_FILL, _WRAP, _BORDER


# Tekst z importu zaczynający się od "=" Excel uznałby za formułę i ją wykonał.
# Oznaczamy takie komórki jako zwykły tekst. Podsumowanie zawiera nasze własne formuły,
# więc tam zabezpieczamy tylko nazwę pliku planu (B3).
def _wylacz_obce_formuly(wb) -> None:
    komorki = [wb['Podsumowanie']['B3']]
    for ws in wb.worksheets:
        if ws.title != 'Podsumowanie':
            komorki.extend(c for wiersz in ws.iter_rows() for c in wiersz)
    for c in komorki:
        if c.data_type == 'f':
            c.data_type = 's'
            c.quotePrefix = True  # zostaje tekstem także po edycji komórki w Excelu


# Buduje skoroszyt z wynikiem przydziału; `litera_map` = {nr_zmiany: litera grupy}
def buduj_skoroszyt(plan, dane: dict, litera_map: dict | None = None, wygenerowano=None) -> Workbook:
    litera_map = litera_map or {}
    wb = Workbook()
    _arkusz_podsumowanie(wb.active, plan, dane, litera_map, wygenerowano)
    _arkusz_przydzial(wb.create_sheet(), dane, litera_map)
    _arkusz_obsadzenie(wb.create_sheet(), dane, litera_map)
    _arkusz_nieprzydzieleni(wb.create_sheet(), dane, litera_map)
    if dane.get('__ostrzezenia_dzialow__'):
        _arkusz_ostrzezenia(wb.create_sheet(), dane['__ostrzezenia_dzialow__'])
    _wylacz_obce_formuly(wb)
    for ws in wb.worksheets:
        ws.sheet_view.zoomScale = 90
        ws.page_setup.orientation = 'landscape'
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    return wb
