# ==============================================================================
# DLA MANAGERA | Wizytówka modułu „przydzialy”
# ------------------------------------------------------------------------------
# Za co odpowiada moduł: dashboard obsady stanowisk.
# Co robi ten plik: przedstawia moduł Django. Włącza go lista INSTALLED_APPS w config/settings.py.
# ==============================================================================

from django.apps import AppConfig

# name wskazuje folder modułu, a verbose_name to nazwa widoczna w panelu /admin/
class PrzydzialyConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.przydzialy'
    verbose_name = 'przydzialy'

