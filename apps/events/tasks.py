from celery import shared_task
from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.message import EmailMessage
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _, override

from apps.registrations.models import Registration

from .caches import invalidate_public_events
from .models import Event


@shared_task
def notify_event_participants(event_id: int, kind: str) -> int:
    event = Event.objects.select_related("venue").filter(pk=event_id).first()
    expected_status = {
        "cancelled": Event.Status.CANCELLED,
        "changed": Event.Status.PUBLISHED,
    }[kind]

    if event is None or event.status != expected_status:
        return 0

    registrations = event.registrations.filter(
        status=Registration.Status.ACTIVE,
    ).select_related("user")

    messages = []
    for registration in registrations:
        user = registration.user
        if not user.email:
            continue

        language = getattr(user, "preferred_language", None)
        with override(language or settings.LANGUAGE_CODE):
            if kind == "cancelled":
                subject = _("Event cancelled")
                body = _("%(title)s has been cancelled.") % {
                    "title": event.title,
                }
            else:
                subject = _("Event details changed")
                body = _("%(title)s now starts at %(time)s at %(venue)s.") % {
                    "title": event.title,
                    "time": date_format(
                        timezone.localtime(event.starts_at),
                        "DATETIME_FORMAT",
                    ),
                    "venue": event.venue.name,
                }

            messages.append(EmailMessage(subject, body, to=[user.email]))

    return get_connection().send_messages(messages) or 0


@shared_task
def complete_past_events() -> int:
    now = timezone.now()

    completed_ids = (
        Event.objects.filter(
            status=Event.Status.PUBLISHED,
            starts_at__lt=now,
        )
        .annotate(
            last_end=Max("schedules__ends_at"),
        )
        .filter(
            last_end__lte=now,
        )
        .values("pk")
    )

    with transaction.atomic():
        count = Event.objects.filter(
            status=Event.Status.PUBLISHED,
            pk__in=completed_ids,
        ).update(status=Event.Status.COMPLETED, updated_at=now)

        if count:
            transaction.on_commit(invalidate_public_events)

    return count
