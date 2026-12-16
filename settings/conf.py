from datetime import timedelta
from decouple import config

SECRET_KEY = config("EVENT_SECRET_KEY", cast=str)
ENV_ID = config("EVENT_ENV_ID", cast=str)


REDIS_HOST = config("REDIS_HOST", default="127.0.0.1")
REDIS_PORT = config("REDIS_PORT", cast=int, default=6379)
REDIS_DB = config("REDIS_DB", cast=int, default=1)

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"redis://{REDIS_HOST}:{REDIS_PORT}/1",
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
        "KEY_PREFIX": "event_space",
    }
}

CELERY_BROKEN_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/0"

# REST framework settings for authentication and permissions
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ), 
    "DEFAULT_PAGINATION_CLASS": (
        "apps.abstracts.paginators.CustomPagination"
    ),
    "PAGE_SIZE": 10, 
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),  # Access token lifetime
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),     # Refresh token lifetime
    "AUTH_HEADER_TYPES": ("Bearer",),  # Authorization header type
}