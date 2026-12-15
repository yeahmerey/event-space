from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image

from apps.categories.models import Category
from apps.events.models import Event, EventImage, EventSchedule
from apps.venues.models import Venue


class Command(BaseCommand):
    help = "Create demo events with images and schedules."

    @transaction.atomic
    def handle(self, *args, **options):
        organizer = get_user_model().objects.order_by("pk").first()
        category = Category.objects.order_by("pk").first()
        venue = Venue.objects.filter(capacity__gte=1).order_by("pk").first()

        if organizer is None or category is None or venue is None:
            raise CommandError(
                "Seed users, categories and venues before running seed_events."
            )

        now = timezone.now()
        event_specs = (
            (
                "Seed Events: Draft",
                Event.Status.DRAFT,
                now + timedelta(days=3),
            ),
            (
                "Seed Events: Published",
                Event.Status.PUBLISHED,
                now + timedelta(days=7),
            ),
            (
                "Seed Events: Completed",
                Event.Status.COMPLETED,
                now - timedelta(days=2),
            ),
        )

        buffer = BytesIO()
        Image.new("RGB", (320, 180), "#315575").save(buffer, format="PNG")
        image_content = buffer.getvalue()

        for title, event_status, starts_at in event_specs:
            event, created = Event.objects.get_or_create(
                title=title,
                organizer=organizer,
                defaults={
                    "description": "Demo event created by seed_events.",
                    "category": category,
                    "venue": venue,
                    "starts_at": starts_at,
                    "capacity": min(50, venue.capacity),
                    "status": event_status,
                },
            )

            EventSchedule.objects.get_or_create(
                event=event,
                title="Opening session",
                defaults={
                    "description": "Welcome and introduction.",
                    "starts_at": event.starts_at,
                    "ends_at": event.starts_at + timedelta(hours=1),
                },
            )

            caption = "Demo event image"
            if not EventImage.objects.filter(
                event=event, caption=caption
            ).exists():
                image = EventImage(event=event, caption=caption)
                image.image.save(
                    f"seed-event-{event.pk}.png",
                    ContentFile(image_content),
                )

            result = "created" if created else "already exists"
            self.stdout.write(f"{event.title} [{event.status}] — {result}")

        self.stdout.write(self.style.SUCCESS("Events seed completed."))
