from datetime import timedelta

from celery import shared_task

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.abstracts.helpers import user_language
from apps.events.models import Event
from apps.registrations.models import Registration

REMINDER_DAYS_AHEAD = 1
DATE_FORMAT = "%d.%m.%Y"
TIME_FORMAT = "%H:%M"


def get_registration(registration_id: int) -> Registration | None:
    return (
        Registration.objects.select_related("user", "event", "ticket")
        .filter(pk=registration_id)
        .first()
    )


def event_data(registration: Registration) -> dict[str, str]:
    starts_at = timezone.localtime(registration.event.starts_at)
    return {
        "event": registration.event.title,
        "date": starts_at.strftime(DATE_FORMAT),
        "time": starts_at.strftime(TIME_FORMAT),
        "code": registration.ticket.code,
    }


def send_registration_email(
    registration: Registration, subject: str, message: str
) -> None:
    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[registration.user.email],
    )


@shared_task
def send_ticket_email(registration_id: int) -> str:
    registration = get_registration(registration_id)
    if registration is None:
        return f"Registration {registration_id} not found"

    data = event_data(registration)
    with translation.override(user_language(registration.user)):
        subject = _('Your ticket for "%(event)s"') % data
        message = (
            _(
                'You are registered for "%(event)s" '
                "on %(date)s at %(time)s.\n\n"
                "Your ticket code: %(code)s"
            )
            % data
        )

    send_registration_email(registration, subject, message)
    return f"Ticket email sent for registration {registration_id}"


@shared_task
def send_cancellation_email(registration_id: int) -> str:
    registration = get_registration(registration_id)
    if registration is None:
        return f"Registration {registration_id} not found"

    data = event_data(registration)
    with translation.override(user_language(registration.user)):
        subject = _('Registration cancelled for "%(event)s"') % data
        message = (
            _(
                'Your registration for "%(event)s" on %(date)s at %(time)s '
                "has been cancelled.\n\n"
                "Ticket %(code)s is no longer valid."
            )
            % data
        )

    send_registration_email(registration, subject, message)
    return f"Cancellation email sent for registration {registration_id}"


@shared_task
def send_event_reminders() -> str:
    tomorrow = timezone.localdate() + timedelta(days=REMINDER_DAYS_AHEAD)
    registrations = Registration.objects.select_related(
        "user", "event", "ticket"
    ).filter(
        status=Registration.Status.ACTIVE,
        event__status=Event.Status.PUBLISHED,
        event__starts_at__date=tomorrow,
    )

    sent = 0
    for registration in registrations:
        data = event_data(registration)
        with translation.override(user_language(registration.user)):
            subject = _('Reminder: "%(event)s" is tomorrow') % data
            message = (
                _(
                    'You are registered for "%(event)s" '
                    "on %(date)s at %(time)s.\n\n"
                    "Your ticket code: %(code)s"
                )
                % data
            )

        send_registration_email(registration, subject, message)
        sent += 1

    return f"Sent {sent} reminders for events on {tomorrow}"
