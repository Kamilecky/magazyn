# ==============================================================================
# DLA MANAGERA | Sprzątanie plików tymczasowych
# ------------------------------------------------------------------------------
# Co robi: usuwa podglądy importów, których nikt nie zatwierdził.
# Po co: te pliki zawierają dane osobowe, więc nie powinny leżeć na dysku bez potrzeby.
# Polecenie nie uruchamia się samo. Na serwerze trzeba je dodać do harmonogramu zadań.
# ==============================================================================

import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.conf import settings

# Domyślna liczba godzin po której plik tymczasowy uznawany jest za przeterminowany
_DEFAULT_AGE_HOURS = 24


# Komenda Django wywoływana z crona lub ręcznie: python manage.py cleanup_tmp_imports
class Command(BaseCommand):
    help = (
        'Usuwa pliki tymczasowe importu (tmp/*.json) starsze niż N godzin. '
        'Domyślnie: 24h. Uruchom przez cron: '
        '0 3 * * * /path/to/venv/bin/python manage.py cleanup_tmp_imports'
    )

    # Definiuje opcjonalne parametry wiersza poleceń
    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=int,
            default=_DEFAULT_AGE_HOURS,
            help=f'Usuń pliki starsze niż N godzin (domyślnie {_DEFAULT_AGE_HOURS}).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Wylistuj pliki do usunięcia bez ich kasowania.',
        )

    # Główna część polecenia: przegląda folder tmp/ i usuwa pliki starsze niż podany limit.
    # Z opcją --dry-run tylko wypisuje, co by usunęła
    def handle(self, *args, **options):
        hours = options['hours']
        dry_run = options['dry_run']
        tmp_dir = Path(settings.BASE_DIR) / 'tmp'

        # Katalog tmp/ tworzony dynamicznie przy pierwszym imporcie — może nie istnieć
        if not tmp_dir.exists():
            self.stdout.write('Katalog tmp/ nie istnieje — nic do zrobienia.')
            return

        # Próg czasowy: pliki zmodyfikowane przed tą chwilą zostaną usunięte
        cutoff = time.time() - hours * 3600
        removed = skipped = 0

        for f in tmp_dir.glob('*.json'):
            if f.stat().st_mtime < cutoff:
                if dry_run:
                    # Tryb podglądu — tylko wypisz co zostałoby usunięte
                    self.stdout.write(f'[dry-run] usunąłbym: {f.name}')
                else:
                    f.unlink()
                removed += 1
            else:
                skipped += 1

        action = 'Znaleziono (dry-run)' if dry_run else 'Usunięto'
        self.stdout.write(
            self.style.SUCCESS(
                f'{action} {removed} plików starszych niż {hours}h; '
                f'pozostawiono {skipped} świeżych.'
            )
        )
