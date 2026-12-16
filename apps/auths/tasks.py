from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import translation
from django.utils.translation import gettext as _

from apps.auths.models import User


def send_user_email(user: User, subject: str, message: str) -> None:
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])


@shared_task
def send_welcome_email(user_id: int) -> None:
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return
    with translation.override(user.preferred_language):
        send_user_email(
            user,
            _("Welcome to Event Space"),
            _("Your account has been created."),
        )


@shared_task
def send_password_reset_email(user_id: int, code: str) -> None:
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return
    with translation.override(user.preferred_language):
        send_user_email(
            user,
            _("Password reset code"),
            _("Your code: %(code)s. It is valid for 5 minutes.")
            % {"code": code},
        )


@shared_task
def remind_incomplete_profiles() -> int:
    users = User.objects.filter(is_active=True, profile__isnull=True)
    count = 0
    for user in users.iterator():
        with translation.override(user.preferred_language):
            send_user_email(
                user,
                _("Complete your profile"),
                _("Please fill in your Event Space profile."),
            )
        count += 1
    return count
