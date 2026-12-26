# ==============================================================================
# DLA MANAGERA | Drobne funkcje pomocnicze
# ------------------------------------------------------------------------------
# Co robi: podaje katalog na pliki tymczasowe importu i liczy numery stron na listach.
# Dane osobowe: pliki w tmp/ zawierają dane z Excela aż do zatwierdzenia importu.
# Porzucone podglądy usuwa polecenie cleanup_tmp_imports (trzeba je uruchamiać cyklicznie).
# ==============================================================================

"""Drobne pomocnicze funkcje współdzielone przez kilka modułów views."""
import uuid
from pathlib import Path

from django.conf import settings


# Zwraca ścieżkę do katalogu tmp/ i tworzy go jeśli nie istnieje
# Używane do przechowywania podglądu importu pomiędzy krokiem upload i confirm
def _tmp_dir() -> Path:
    d = Path(settings.BASE_DIR) / 'tmp'
    d.mkdir(exist_ok=True)
    return d


# Zwraca ścieżkę podglądu importu, albo None gdy identyfikator jest błędny lub pliku nie ma.
# Identyfikator przychodzi z przeglądarki, więc przyjmujemy tylko poprawny UUID. Inaczej wartość
# typu "../plik" pozwalałaby czytać i kasować pliki spoza katalogu tmp/.
def _plik_podgladu(tmp_uuid: str) -> Path | None:
    try:
        sciezka = _tmp_dir() / f'{uuid.UUID(tmp_uuid)}.json'
    except (ValueError, AttributeError, TypeError):
        return None
    return sciezka if sciezka.exists() else None


# Oblicza zakres numerów stron do wyświetlenia w paginacji (±3 od bieżącej strony)
def _page_range(page_obj, paginator):
    current = page_obj.number
    total = paginator.num_pages
    start = max(1, current - 3)
    end = min(total, current + 3)
    return range(start, end + 1), start, end
