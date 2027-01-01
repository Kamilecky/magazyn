# ==============================================================================
# DLA MANAGERA | Strony błędów
# ------------------------------------------------------------------------------
# Co robi: pokazuje czytelną stronę, gdy adres nie istnieje (404) albo gdy w programie
# wystąpił błąd (500). Działa w trybie produkcyjnym (DEBUG wyłączony).
# ==============================================================================

from django.shortcuts import render


# Adres nie istnieje. Parametr exception przekazuje Django
def error_404(request, exception):
    return render(request, '404.html', status=404)


# Nieoczekiwany błąd programu. Użytkownik nie widzi szczegółów technicznych
def error_500(request):
    return render(request, '500.html', status=500)
