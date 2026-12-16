from django.conf import settings

from apps.auths.models import User


def user_language(user: User) -> str:
    return user.preferred_language or settings.LANGUAGE_CODE
