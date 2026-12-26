# ==============================================================================
# DLA MANAGERA | Ustawienia aplikacji
# ------------------------------------------------------------------------------
# Co robi: zbiera w jednym miejscu konfigurację, m.in. bazę danych, bezpieczeństwo
# i parametry algorytmu przydziału.
# Ważne: tajny klucz nie jest wpisany w kod. Wczytujemy go z pliku .env, który jest
# osobny dla każdego środowiska (komputer programisty, serwer).
# ==============================================================================

from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')

# Lista modułów. Nazwy „django...” są gotowe, „apps....” to nasz kod, a „axes” blokuje
# zgadywanie haseł.
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'axes',
    'apps.konta',
    'apps.stanowiska',
    'apps.przydzialy',
    'apps.pracownicy',
    'apps.notatki',
]

# Każde wejście na stronę przechodzi kolejno przez te „filtry”, np. kontrolę sesji i logowania.
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',
]

AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# django-axes: blokada po 5 nieudanych próbach logowania przez 15 minut
AXES_FAILURE_LIMIT = 5
# Liczymy próby na konto, a nie na adres IP. Dzięki temu pomyłki jednej osoby nie blokują
# całego biura, a zgadywanie hasła z wielu adresów też kończy się blokadą.
AXES_LOCKOUT_PARAMETERS = ['username']
AXES_COOLOFF_TIME = 0.25          # godziny — 0.25h = 15 minut
AXES_RESET_ON_SUCCESS = True      # odblokuj przy pomyślnym logowaniu
AXES_LOCKOUT_TEMPLATE = 'konta/zablokowany.html'

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Baza danych. Domyślnie jest to jeden plik (SQLite), wygodny dla programisty.
# Inną bazę, np. PostgreSQL, wskazuje się w .env (DATABASE_URL) bez zmiany kodu.
DATABASES = {
    'default': env.db('DATABASE_URL', default=f'sqlite:///{BASE_DIR / "db.sqlite3"}'),
}

# Wymagania wobec haseł: m.in. minimalna długość i odrzucanie haseł popularnych.
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'pl-pl'
TIME_ZONE = 'Europe/Warsaw'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/konta/login/'
LOGIN_REDIRECT_URL = '/konta/dashboard/'
LOGOUT_REDIRECT_URL = '/konta/login/'

# Największy dozwolony plik Excel w megabajtach (można zmienić w .env).
MAX_IMPORT_FILE_SIZE_MB = env.int('MAX_IMPORT_FILE_SIZE_MB', default=10)

# apps.pracownicy — silnik przydziału (NetworkX min-cost flow), patrz przydzial_flow.py
# „Pokrętła” algorytmu: kara za niewłaściwy dział, waga kompetencji, kara za brak oceny.
# Kara za dział musi być dużo większa od pozostałych, bo inaczej zmieni się kolejność zasad.
PRZYDZIAL_PENALTY_DZIAL = env.int('PRZYDZIAL_PENALTY_DZIAL', default=10_000)
PRZYDZIAL_KOSZT_MAX_KOMPETENCJI = env.int('PRZYDZIAL_KOSZT_MAX_KOMPETENCJI', default=10)
PRZYDZIAL_BRAK_KOMPETENCJI_PENALTY = env.int('PRZYDZIAL_BRAK_KOMPETENCJI_PENALTY', default=1)

# Dodatkowa ochrona włączana na serwerze produkcyjnym: wymuszone szyfrowanie
# połączenia (HTTPS) i bezpieczne ciasteczka.
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000  # 1 rok
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
