# ==============================================================================
# DLA MANAGERA | Wizytówka modułu „notatki”
# ------------------------------------------------------------------------------
# Za co odpowiada moduł: krótkie notatki zespołu.
# Co robi ten plik: przedstawia moduł Django. Włącza go lista INSTALLED_APPS w config/settings.py.
# ==============================================================================

from django.apps import AppConfig

# name wskazuje folder modułu, a verbose_name to nazwa widoczna w panelu /admin/
class NotatkiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.notatki'
    verbose_name = 'notatki'
