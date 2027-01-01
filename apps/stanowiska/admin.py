# ==============================================================================
# DLA MANAGERA | Stanowiska w panelu administratora
# ------------------------------------------------------------------------------
# Co robi: ustala, jakie kolumny i filtry ma lista stanowisk w panelu /admin/.
# ==============================================================================

from django.contrib import admin
from .models import Stanowisko


# Lista stanowisk z wymaganiami i limitem osób
@admin.register(Stanowisko)
class StanowiskoAdmin(admin.ModelAdmin):
    list_display = ['nazwa', 'wymagana_sila_kg', 'praca_stojaca', 'praca_przy_monitorze', 'wymaga_komputera', 'max_pracownikow', 'aktywne']
    list_filter = ['aktywne', 'praca_stojaca', 'praca_przy_monitorze', 'wymaga_komputera']
    search_fields = ['nazwa']
