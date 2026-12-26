# ==============================================================================
# DLA MANAGERA | Adresy modułu kont
# ------------------------------------------------------------------------------
# Adresy z tego pliku zaczynają się od /konta/ (początek nadaje config/urls.py).
# ==============================================================================

from django.urls import path
from . import views

app_name = 'konta'

urlpatterns = [
    path('dashboard/', views.dashboard, name='dashboard'),
]
