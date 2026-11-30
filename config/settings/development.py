import os

from .base import *  # noqa: F403

DEBUG = True

_extra_hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
ALLOWED_HOSTS = list(dict.fromkeys(["localhost", "127.0.0.1", "10.0.2.2", *_extra_hosts]))

if "DJANGO_SECRET_KEY" not in os.environ:
    SECRET_KEY = "django-insecure-dev-key-change-in-production"  # nosec B105
