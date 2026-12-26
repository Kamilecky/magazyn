# ==============================================================================
# DLA MANAGERA | Strona startowa po zalogowaniu
# ------------------------------------------------------------------------------
# Co robi: kieruje użytkownika po zalogowaniu na listę pracowników.
# Samo logowanie i wylogowanie obsługują gotowe widoki Django (patrz config/urls.py).
# ==============================================================================

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required


# Przekierowanie po zalogowaniu — wszystkie role trafiają na listę pracowników.
# Admin ma dodatkowo link do panelu Django (/admin/) w sidebarze (base.html),
# ale start w normalnym UI aplikacji, nie w /admin/, żeby miał dostęp do wszystkich
# funkcji programu (import, przydział, macierz procesowa, notatki) bez ręcznego wpisywania URLi.
@login_required
def dashboard(request):
    return redirect('pracownicy:lista')
