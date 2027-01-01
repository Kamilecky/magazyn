# ==============================================================================
# DLA MANAGERA | Dodatki do szablonów HTML
# ------------------------------------------------------------------------------
# Co robi: dodaje dwie małe funkcje, których można użyć w plikach HTML: pobranie wartości
# ze słownika oraz zamianę listy kompetencji na format czytelny dla przeglądarki (JSON).
# ==============================================================================

import json
from django import template

register = template.Library()


# Użycie w HTML: {{ slownik|get_item:klucz }}. Gdy klucza nie ma, zwraca None zamiast błędu
@register.filter
def get_item(dictionary, key):
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None


# Skraca listę kompetencji do trzech pól: n = nazwa, d = dział, v = wynik.
# Korzysta z niej dymek z kompetencjami na liście pracowników
@register.filter
def kompetencje_json(komp_lista):
    return json.dumps(
        [{'n': k.aktywnosc.nazwa, 'd': k.aktywnosc.dzial, 'v': round(float(k.wynik), 2)}
         for k in (komp_lista or [])],
        ensure_ascii=False,
    )
