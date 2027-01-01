# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 3 z 9: kto ma do czego dostęp
# ------------------------------------------------------------------------------
# Co robi: to „bramkarz”. Zanim uruchomi się chroniona funkcja, sprawdza rolę użytkownika.
# Jak wygląda w użyciu: linia @wymaga_roli('admin') nad funkcją oznacza „tylko dla
# administratora". Taki dopisek z małpą nazywa się dekoratorem.
#
# Zasady w skrócie:
#     HR, kierownik, admin  przeglądają dane, importują pliki Excel i uruchamiają przydział
#     konto bez roli        nie widzi żadnych danych (rolę nadaje administrator)
#     tylko admin           usuwa pracowników i plany, zmienia stanowiska
# Blokada po 5 błędnych hasłach jest ustawiona w config/settings.py (AXES_...).
# ==============================================================================

from functools import wraps
from django.shortcuts import render, redirect
from django.contrib import messages
from .models import Profil


# Odczyt roli z powiązanego profilu; None gdy profil nie istnieje (nowo utworzone konto)
def _get_rola(user):
    try:
        return user.profil.rola
    except Profil.DoesNotExist:
        return None


# Generuje odpowiedź HTTP 403 z komunikatem błędu (nie przekierowanie)
def _brak_dostepu(request, komunikat):
    messages.error(request, komunikat)
    return render(request, 'konta/brak_dostepu.html', {'komunikat': komunikat}, status=403)


def _wymaga_roli_wsrod(*dozwolone_role, komunikat):
    """Wspólna implementacja dla wszystkich poniższych dekoratorów kontroli dostępu.
    Niezalogowany → redirect na login. Zalogowany z błędną rolą → 403 (nie redirect).
    Django superuser (`is_superuser`) zawsze przechodzi — ma pełny dostęp niezależnie
    od tego, czy ma przypisany `Profil` z rolą (konto zakładane przez `createsuperuser`
    nie ma automatycznie żadnego Profilu, patrz `apps/konta/models.py`).
    """
    # Przyjmuje widok (funkcję obsługującą stronę) i zwraca jego wersję ze sprawdzaniem roli
    def decorator(view_func):
        # Ta funkcja uruchamia się przy każdym wejściu na chronioną stronę:
        # brak logowania → strona logowania, dobra rola → widok, zła rola → odmowa (403)
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if request.user.is_superuser or _get_rola(request.user) in dozwolone_role:
                return view_func(request, *args, **kwargs)
            return _brak_dostepu(request, komunikat)
        return wrapper
    return decorator


def wymaga_roli(*role):
    """Decorator dla function-based views.
    Przykład: @wymaga_roli('admin') lub @wymaga_roli('admin', 'hr')
    """
    return _wymaga_roli_wsrod(*role, komunikat=f'Brak dostępu – wymagana rola: {", ".join(role)}.')


# Dostęp dla roli hr oraz admin
tylko_hr = _wymaga_roli_wsrod('hr', 'admin', komunikat='Brak dostępu – ta strona jest dostępna tylko dla roli HR.')

# Dostęp dla roli kierownik oraz admin
tylko_kierownik = _wymaga_roli_wsrod(
    'kierownik', 'admin', komunikat='Brak dostępu – ta strona jest dostępna tylko dla roli Kierownika.'
)

# Dostęp dla hr, kierownik oraz admin — wyklucza tylko niezalogowanych i nieznane role
hr_lub_kierownik = _wymaga_roli_wsrod(
    'hr', 'kierownik', 'admin', komunikat='Twoje konto nie ma jeszcze roli. Poproś administratora o jej nadanie.'
)
