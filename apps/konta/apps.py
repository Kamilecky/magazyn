# ==============================================================================
# DLA MANAGERA | Wizytówka modułu „konta”
# ------------------------------------------------------------------------------
# Za co odpowiada moduł: logowanie, role użytkowników i strona główna.
# Co robi ten plik: przedstawia moduł Django. Włącza go lista INSTALLED_APPS w config/settings.py.
# ==============================================================================

from django.apps import AppConfig

# name wskazuje folder modułu, a verbose_name to nazwa widoczna w panelu /admin/
class KontaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.konta'
    verbose_name = 'konta'

