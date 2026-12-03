from datetime import timedelta
from decouple import config

SECRET_KEY = config("EVENT_SECRET_KEY", cast=str)
ENV_ID = config("EVENT_ENV_ID", cast=str)

# REST framework settings for authentication and permissions
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ), 
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),  # Access token lifetime
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),     # Refresh token lifetime
    "AUTH_HEADER_TYPES": ("Bearer",),  # Authorization header type
}