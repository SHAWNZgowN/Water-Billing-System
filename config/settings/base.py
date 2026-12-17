import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")

DEBUG = False

ALLOWED_HOSTS = []

INSTALLED_APPS = [
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    # Local apps
    "apps.billing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Password Hashers - Argon2id preferred for new passwords, with fallback to legacy hashers
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Meter Reading & Import Settings
ABNORMAL_CONSUMPTION_THRESHOLD = 50.0  # Cubic meters threshold to flag abnormal consumption
METER_READING_CSV_MAX_SIZE = 5 * 1024 * 1024  # 5 MB maximum CSV upload size
METER_READING_IMAGE_MAX_SIZE = 5 * 1024 * 1024  # 5 MB maximum meter image upload size

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {
        "auth_token": "20/minute",  # nosec B105
        "plumber_submission": "120/hour",  # Field reading throttle per authenticated plumber
        "anon": "100/day",
        "user": "1000/day",
    },
    "NUM_PROXIES": int(os.environ.get("DRF_NUM_PROXIES", "0")),
    "DEFAULT_PAGINATION_CLASS": "apps.billing.pagination.StandardPageNumberPagination",
    "PAGE_SIZE": 50,
}

# Generated Plumber mobile API contract. The schema is generated from the DRF
# views/serializers; Swagger UI is a development aid, never the source of truth.
SPECTACULAR_SETTINGS = {
    "TITLE": "Cortes WaterWorks Plumber API",
    "DESCRIPTION": (
        "Versioned contract for the Meter Reader mobile client covering JWT "
        "authentication, Route Assignment worklists, ordered Route Stops, Meter "
        "Reading submission and idempotent retries, reading history, and "
        "permission-checked meter images."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# SimpleJWT Configuration for Mobile Plumber API
# Note: DEFAULT_AUTHENTICATION_CLASSES remains SessionAuthentication for Admin/browser flows.
# Plumber API endpoints explicitly declare JWTAuthentication.
# Explicit Token Lifetimes:
# - ACCESS_TOKEN_LIFETIME: 60 minutes (1 hour mobile active field session)
# - REFRESH_TOKEN_LIFETIME: 7 days (weekly mobile re-authentication window)
# SIGNING_KEY dynamically inherits settings.SECRET_KEY without hardcoded secrets.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "CHECK_REVOKE_TOKEN": True,  # nosec B105
    "UPDATE_LAST_LOGIN": False,
    "ALGORITHM": "HS256",
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

JAZZMIN_SETTINGS = {
    "site_title": "WaterWorks Admin",
    "site_header": "Cortes WaterWorks",
    "site_brand": "WaterWorks",
    "welcome_sign": "Welcome to Cortes WaterWorks Billing System",
}
