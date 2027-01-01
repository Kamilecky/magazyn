# ==============================================================================
# DLA MANAGERA | Wizytówka modułu „pracownicy”
# ------------------------------------------------------------------------------
# Za co odpowiada moduł: pracownicy, plany dnia i przydział do pracy (główna część systemu).
# Co robi ten plik: przedstawia moduł Django. Włącza go lista INSTALLED_APPS w config/settings.py.
# ==============================================================================

from django.apps import AppConfig


# name wskazuje folder modułu, a verbose_name to nazwa widoczna w panelu /admin/
class PracownicyConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.pracownicy'
    verbose_name = 'Pracownicy'
