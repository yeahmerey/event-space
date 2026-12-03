from django.conf import settings
from django.utils import translation
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.auths.caches import PreferredLanguageCacheAccessor


class UserLanguageMiddleware:
    """
    Activate the authenticated user's preferred language.

    Must be placed after LocaleMiddleware and AuthenticationMiddleware.
    LocaleMiddleware picks a language from the Accept-Language header;
    this middleware overrides it with User.preferred_language
    (read from Redis cache first, then from the database).
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.jwt_authentication = JWTAuthentication()

    def get_user(self, request):
        # Session users (Django admin) are resolved by AuthenticationMiddleware.
        if request.user.is_authenticated:
            return request.user

        # API users send a JWT. DRF authenticates them only inside the view,
        # so the token is read here only to find out the user's language.
        try:
            result = self.jwt_authentication.authenticate(request)
        except AuthenticationFailed:
            return None

        return result[0] if result else None

    def __call__(self, request):
        user = self.get_user(request)

        if user is None:
            return self.get_response(request)

        language = PreferredLanguageCacheAccessor.get(user.pk)

        if language is None:
            language = user.preferred_language
            PreferredLanguageCacheAccessor.set(user.pk, language)

        if language in dict(settings.LANGUAGES):
            translation.activate(language)
            request.LANGUAGE_CODE = language

        return self.get_response(request)
