# ==============================================================================
# DLA MANAGERA | Adresy modułu notatek
# ------------------------------------------------------------------------------
# Adresy z tego pliku zaczynają się od /notatki/ (początek nadaje config/urls.py).
# ==============================================================================

from django.urls import path
from . import views

app_name = 'notatki'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('dodaj/', views.dodaj, name='dodaj'),
    path('<int:pk>/usun/', views.usun, name='usun'),
]
