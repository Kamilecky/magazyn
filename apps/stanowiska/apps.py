# ==============================================================================
# DLA MANAGERA | Wizytówka modułu „stanowiska”
# ------------------------------------------------------------------------------
# Za co odpowiada moduł: katalog stanowisk w magazynie.
# Co robi ten plik: przedstawia moduł Django. Włącza go lista INSTALLED_APPS w config/settings.py.
# ==============================================================================

from django.apps import AppConfig

# name wskazuje folder modułu, a verbose_name to nazwa widoczna w panelu /admin/
class StanowiskaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.stanowiska'
    verbose_name = 'stanowiska'

