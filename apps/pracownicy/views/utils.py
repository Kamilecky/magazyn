# ==============================================================================
# DLA MANAGERA | Drobne funkcje pomocnicze
# ------------------------------------------------------------------------------
# Co robi: podaje katalog na pliki tymczasowe importu i liczy numery stron na listach.
# Dane osobowe: pliki w tmp/ zawierają dane z Excela aż do zatwierdzenia importu.
# Porzucone podglądy usuwa polecenie cleanup_tmp_imports (trzeba je uruchamiać cyklicznie).
# ==============================================================================

"""Drobne pomocnicze funkcje współdzielone przez kilka modułów views."""
from pathlib import Path

from django.conf import settings


# Zwraca ścieżkę do katalogu tmp/ i tworzy go jeśli nie istnieje
# Używane do przechowywania podglądu importu pomiędzy krokiem upload i confirm
def _tmp_dir() -> Path:
    d = Path(settings.BASE_DIR) / 'tmp'
    d.mkdir(exist_ok=True)
    return d


# Oblicza zakres numerów stron do wyświetlenia w paginacji (±3 od bieżącej strony)
def _page_range(page_obj, paginator):
    current = page_obj.number
    total = paginator.num_pages
    start = max(1, current - 3)
    end = min(total, current + 3)
    return range(start, end + 1), start, end
