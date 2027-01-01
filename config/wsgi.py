# ==============================================================================
# DLA MANAGERA | Wejście dla serwera WWW (WSGI)
# ------------------------------------------------------------------------------
# Co robi: przez ten plik serwer produkcyjny uruchamia aplikację i przekazuje jej zapytania.
# Plik wygenerowało Django i zwykle się go nie zmienia.
# ==============================================================================

"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()
