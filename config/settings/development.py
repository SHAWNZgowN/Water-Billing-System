import os

from .base import *  # noqa: F403

DEBUG = True

ALLOWED_HOSTS = ['localhost', '127.0.0.1']

if 'DJANGO_SECRET_KEY' not in os.environ:
    SECRET_KEY = 'django-insecure-dev-key-change-in-production'  # nosec B105
