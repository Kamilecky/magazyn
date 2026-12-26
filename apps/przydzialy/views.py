# ==============================================================================
# DLA MANAGERA | Dashboard obsady (część niedokończona)
# ------------------------------------------------------------------------------
# Co robi: pokazuje listę stanowisk, liczbę pracowników i ostatni plan.
# Warto wiedzieć: obsada pokazuje tu zawsze 0, bo ekran nie jest połączony z nowym
# algorytmem. Prawdziwe wyniki są na stronie „Plany dzienne” -> „Wyniki”
# (apps/pracownicy/views/przydzial.py).
# ==============================================================================

from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from apps.stanowiska.models import Stanowisko
from apps.pracownicy.models import Pracownik, PlanDzienny


# Dashboard obsady — wyświetla stanowiska z aktualną liczbą przydzielonych pracowników
# Obsada zawsze wynosi 0 (stary system PlanZmiany jest wyłączony; dane z nowego modułu pracownicy)
@login_required
def dashboard(request):
    stanowiska = Stanowisko.objects.filter(aktywne=True)
    pracownicy_count = Pracownik.objects.count()
    # Ostatni zaimportowany plan dzienny — pokazywany jako kontekst na dashboardzie
    plan = PlanDzienny.objects.order_by('-data_importu').first()

    obsada = []
    for s in stanowiska:
        obsada.append({
            'stanowisko': s,
            'aktualnie': 0,       # brak danych z nowego systemu przydziałów
            'proc': 0,
            'kolor': 'secondary',
            'pracownicy': [],
        })

    return render(request, 'przydzialy/dashboard.html', {
        'obsada': obsada,
        'pracownicy_count': pracownicy_count,
        'ostatni_plan': plan,
    })
