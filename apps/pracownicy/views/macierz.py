# ==============================================================================
# DLA MANAGERA | Macierz procesowa: kto jest w czym najlepszy
# ------------------------------------------------------------------------------
# Co robi: dla każdej z 57 grup prac pokazuje do 8 osób z najwyższą średnią oceną oraz
# to, które czynności z macierzy istnieją w bazie.
# Po co: widać, gdzie mamy ekspertów, a gdzie brakuje przeszkolonych osób.
# ==============================================================================

"""Widok macierzy procesowej — pokrycie grup procesowych i ranking pracowników."""
from django.db.models import Avg, Count
from django.shortcuts import render

from apps.konta.decorators import hr_lub_kierownik
from ..grupy_procesowe import GRUPY_PROCESOWE
from ..models import Aktywnosc, KompetencjaPracownika


# Wyświetla macierz 57 grup procesowych z top-8 pracownikami i statystykami pokrycia
@hr_lub_kierownik
def macierz_procesowa(request):
    # tryb='ranking' pokazuje top pracowników; tryb='mapowanie' pokazuje które czynności są w DB
    tryb = request.GET.get('tryb', 'ranking')

    # Słownik wszystkich aktywności w DB: nazwa → pk (do sprawdzenia pokrycia)
    db_aktywnosci = {a.nazwa: a.pk for a in Aktywnosc.objects.only('pk', 'nazwa')}

    wynik_grup = []
    total_czynnosci_pdf = 0
    total_matched = 0

    for g in GRUPY_PROCESOWE:
        czynnosci_pdf = g['czynnosci']
        total_czynnosci_pdf += len(czynnosci_pdf)

        matched_ids = []
        matched_names = []
        unmatched_names = []
        # Sprawdź które czynności z grupy istnieją w bazie danych
        for nazwa in czynnosci_pdf:
            pk = db_aktywnosci.get(nazwa)
            if pk:
                matched_ids.append(pk)
                matched_names.append(nazwa)
                total_matched += 1
            else:
                unmatched_names.append(nazwa)

        # Top 8 pracowników z najwyższą średnią kompetencją dla tej grupy
        top = []
        if matched_ids:
            top = list(
                KompetencjaPracownika.objects
                .filter(aktywnosc_id__in=matched_ids, wynik__gt=0)
                .values('pracownik__pk', 'pracownik__imie', 'pracownik__nazwisko',
                        'pracownik__zmiana_grupa')
                .annotate(
                    sredni_wynik=Avg('wynik'),
                    liczba_aktywnosci=Count('aktywnosc_id', distinct=True),
                )
                .order_by('-sredni_wynik')[:8]
            )

        # Komplet danych jednej karty: grupa, rozpoznane i nierozpoznane czynności, ranking
        wynik_grup.append({
            'nr': g['nr'],
            'nazwa': g['nazwa'],
            'czynnosci_pdf': czynnosci_pdf,
            'matched_names': matched_names,
            'unmatched_names': unmatched_names,
            'matched_count': len(matched_ids),
            'total_count': len(czynnosci_pdf),
            'top': top,
        })

    # Liczby do kafelków na górze strony
    grupy_z_danymi = sum(1 for g in wynik_grup if g['top'])
    grupy_bez_danych = sum(1 for g in wynik_grup if not g['czynnosci_pdf'])

    # Przekaż wszystko do szablonu
    return render(request, 'pracownicy/macierz_procesowa.html', {
        'grupy': wynik_grup,
        'tryb': tryb,
        'stat_grup': len(GRUPY_PROCESOWE),
        'stat_czynnosci': total_czynnosci_pdf,
        'stat_matched': total_matched,
        'stat_unmatched': total_czynnosci_pdf - total_matched,
        'stat_z_danymi': grupy_z_danymi,
        'stat_bez_def': grupy_bez_danych,
        'workflow': request.GET.get('workflow') == '1',
    })
