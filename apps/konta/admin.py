# ==============================================================================
# DLA MANAGERA | Role w panelu administratora
# ------------------------------------------------------------------------------
# Co robi: dzięki temu plikowi administrator nadaje role w panelu /admin/.
# ==============================================================================

from django.contrib import admin
from .models import Profil


# Lista kont z rolami: filtr po roli, szukanie po loginie i adresie e-mail
@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ['uzytkownik', 'rola']
    list_filter = ['rola']
    search_fields = ['uzytkownik__username', 'uzytkownik__email']
