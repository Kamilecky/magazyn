# ==============================================================================
# DLA MANAGERA | Notatki w panelu administratora
# ------------------------------------------------------------------------------
# Co robi: ustala, jak lista notatek wygląda w panelu /admin/.
# ==============================================================================

from django.contrib import admin
from .models import Notatka


# Lista notatek: filtr po autorze i szukanie w treści
@admin.register(Notatka)
class NotatkaAdmin(admin.ModelAdmin):
    list_display = ['tresc', 'autor', 'created_at']
    list_filter = ['autor']
    search_fields = ['tresc']
