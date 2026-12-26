# ==============================================================================
# DLA MANAGERA | Adresy dashboardu obsady
# ------------------------------------------------------------------------------
# Adresy z tego pliku zaczynają się od /przydzialy/ (początek nadaje config/urls.py).
# ==============================================================================

from django.urls import path
from . import views

app_name = 'przydzialy'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
]
