from datetime import timedelta
from django.contrib.auth import get_user_model
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Sum, Count, Q
from django.utils import timezone

from apps.events.models import Event
from apps.venues.models import Venue


@shared_task
def notify_organizers_venue_deactivated(venue_id: int) -> str:
    venue = Venue.objects.get(id=venue_id)

    emails = list(
        Event.objects.filter(
            venue=venue,
            starts_at__gte=timezone.now(),
            status=Event.Status.PUBLISHED,
        )
        .exclude(organizer__email="")
        .values_list("organizer__email", flat=True)
        .distinct()
    )

    if emails:
        send_mail(
            subject=f"Venue deactivated: {venue.name}",
            message=(
                f"The venue '{venue.name}' has been deactivated. "
                "Please review your upcoming events."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=emails,
            fail_silently=False,
        )

    return f"Notified {len(emails)} organizers about {venue.name}"


@shared_task
def generate_venue_occupancy_report() -> str:
    now = timezone.now()
    next_week = now + timedelta(days=7)
    User = get_user_model()
    event_filter = Q(
        events__starts_at__gte=now,
        events__starts_at__lte=next_week, 
        events__status=Event.Status.PUBLISHED,
    )
    venues = Venue.objects.filter(
        is_active=True
    ).annotate(
        event_count=Count(
            "events", filter=event_filter
        ),
        planned_capacity=Sum(
            "events__capacity", 
            filter=event_filter,
            default=0, 
        )
    )

    report_lines = []

    for venue in venues:
        event_count = venue.event_count
        planned_capacity = venue.planned_capacity

        load_percent = round(
            planned_capacity / venue.capacity * 100, 2
        ) if venue.capacity else 0

        report_lines.append(
            f"{venue.name} ({venue.city}): "
            f"{event_count} events, "
            f"planned capacity {planned_capacity}/{venue.capacity}, "
            f"load {load_percent}%"
        )

    staff_emails = list(
        User.objects.filter(is_staff=True)
        .exclude(email="")
        .values_list("email", flat=True)
    )

    User = get_user_model()


    message = "\n".join(report_lines) or "No upcoming events in the next 7 days."

    if staff_emails:
        send_mail(
            subject="Venue occupancy report — next 7 days",
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=staff_emails,
            fail_silently=False,
        )

    return f"Venue report generated for {len(report_lines)} venues"