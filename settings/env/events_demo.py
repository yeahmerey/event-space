import os

from celery import Celery
from decouple import config

from settings.env.local import *  # noqa: F401,F403
from settings.env.local import BASE_DIR
from settings.env.local import MIDDLEWARE as LOCAL_MIDDLEWARE

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings.env.events_demo")

ROOT_URLCONF = "settings.events_demo_urls"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": config(
            "EVENT_DEMO_DB",
            default=os.path.join(BASE_DIR, "events-demo.sqlite3"),
        ),
    },
}

LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", "English"),
    ("ru", "Русский"),
    ("kk", "Қазақша"),
]
MIDDLEWARE = list(LOCAL_MIDDLEWARE)
session_middleware = "django.contrib.sessions.middleware.SessionMiddleware"
MIDDLEWARE.insert(
    MIDDLEWARE.index(session_middleware) + 1,
    "django.middleware.locale.LocaleMiddleware",
)

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": config(
            "EVENT_REDIS_URL", default="redis://127.0.0.1:6379/9",
        ),
        "KEY_PREFIX": "eventspace-demo",
    },
}


CELERY_BROKER_URL = config(
    "EVENT_CELERY_BROKER_URL",
    default="redis://127.0.0.1:6379/10",
)
CELERY_BEAT_SCHEDULE = {
    "complete-past-events": {
        "task": "apps.events.tasks.complete_past_events",
        "schedule": 15.0,
    },
}

celery_app = Celery("eventspace_demo")
celery_app.config_from_object("django.conf:settings", namespace="CELERY")
celery_app.autodiscover_tasks()
