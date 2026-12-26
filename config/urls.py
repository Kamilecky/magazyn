# ==============================================================================
# DLA MANAGERA | PRZYSTANEK 1 z 9: mapa aplikacji (zacznij tutaj)
# ------------------------------------------------------------------------------
# Co robi cała aplikacja, w jednym zdaniu: na podstawie plików Excel (plan pracy,
# lista pracowników, ich umiejętności i nieobecności) podpowiada, kto ma pracować
# przy jakiej czynności na danej zmianie.
#
# Co robi ten plik: to „spis treści”. Łączy adres w przeglądarce z częścią programu,
# która go obsługuje, np. /pracownicy/ prowadzi do katalogu apps/pracownicy.
#
# Droga danych od Excela do wyniku:
#     pliki Excel -> kontrola i podgląd -> baza danych -> algorytm przydziału
#                 -> strona z wynikami -> raport Excel
#
# Proponowana kolejność oprowadzania (ok. 1 plik = 1 temat rozmowy):
#     1. config/urls.py                        mapa aplikacji
#     2. apps/pracownicy/models.py             jakie dane przechowujemy
#     3. apps/konta/decorators.py              kto ma do czego dostęp
#     4. apps/pracownicy/views/import_plan.py  jak wczytujemy Excela
#     5. apps/pracownicy/views/fuzzy_matching.py  jak łączymy różne nazwy tej samej pracy
#     6. apps/pracownicy/przydzial_flow.py     zasady i matematyka przydziału
#     7. apps/pracownicy/views/przydzial.py    przydział krok po kroku
#     8. apps/pracownicy/eksport_excel.py      raport dla użytkownika
#     9. apps/pracownicy/tests.py              skąd wiemy, że to działa
#
# Słowniczek (te słowa wracają w całym kodzie):
#     model      opis jednej tabeli w bazie danych
#     widok      funkcja, która obsługuje wejście na stronę lub kliknięcie przycisku
#     szablon    plik HTML, czyli wygląd strony (katalog templates/)
#     parser     kod, który czyta plik Excel i wyciąga z niego dane
#     migracja   zapisana zmiana struktury bazy (pliki generuje Django)
#     pk         unikalny numer rekordu w bazie
#     etat / APT pracownik własny / pracownik z agencji
#     filler     osoba, dla której nie znalazło się miejsce w planie
# ==============================================================================

from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', lambda request: redirect('konta:dashboard'), name='home'),
    path('konta/login/', auth_views.LoginView.as_view(), name='login'),
    path('konta/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('konta/', include('apps.konta.urls')),
    path('przydzialy/', include('apps.przydzialy.urls')),
    path('pracownicy/', include('apps.pracownicy.urls')),
    path('import/', include(('apps.pracownicy.urls_import', 'import_danych'))),
    path('notatki/', include('apps.notatki.urls')),
    path('stanowiska/', include('apps.stanowiska.urls')),
]

# Własne strony błędów zamiast technicznych komunikatów (patrz config/views.py).
handler404 = 'config.views.error_404'
handler500 = 'config.views.error_500'
