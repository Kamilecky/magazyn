# ==============================================================================
# DLA MANAGERA | Adresy katalogu stanowisk
# ------------------------------------------------------------------------------
# Adresy z tego pliku zaczynają się od /stanowiska/ (początek nadaje config/urls.py).
# Zapis <int:pk> oznacza numer rekordu, np. /stanowiska/5/ to stanowisko nr 5.
# ==============================================================================

from django.urls import path
from . import views

app_name = 'stanowiska'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('dodaj/', views.dodaj, name='dodaj'),
    path('<int:pk>/', views.podglad, name='podglad'),
    path('<int:pk>/edytuj/', views.edytuj, name='edytuj'),
    path('<int:pk>/usun/', views.usun, name='usun'),
]
