from datetime import timedelta
from io import BytesIO
from typing import Any

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.categories.models import Category
from apps.events.models import Event, EventImage, EventSchedule
from apps.venues.models import Venue


TOPICS = (
    "Open Source Meetup",
    "Acoustic Sessions",
    "Community Run",
    "Learning Lab",
    "Founders Forum",
    "Design Workshop",
    "Science Talks",
    "Game Night",
    "Wellness Seminar",
    "Culture Festival",
)
COLORS = ("#174461", "#743953", "#126657", "#493675")


def cover_file(number: int) -> ContentFile:
    """Build a small offline image fixture with Pillow."""
    image = Image.new("RGB", (800, 400), COLORS[number % len(COLORS)])
    draw = ImageDraw.Draw(image)
    draw.text((40, 100), "EventSpace", fill="white", font_size=52)
    draw.text((42, 190), f"Session {number:02d}", fill="white", font_size=32)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return ContentFile(buffer.getvalue())


def ensure_cover(event: Event, number: int) -> None:
    caption = f"EventSpace demo cover {number:02d}"
    cover = event.images.filter(caption=caption).first()
    if cover is None:
        cover = EventImage(event=event, caption=caption)

    storage = cover.image.storage
    if cover.image and storage.exists(cover.image.name):
        return

    # Reuse a file left by a previous database reset or rolled-back seed.
    filename = f"eventspace-demo-{number:02d}.png"
    path = cover.image.field.generate_filename(cover, filename)
    if storage.exists(path):
        cover.image.name = path
    else:
        cover.image.save(filename, cover_file(number), save=False)
    cover.full_clean()
    cover.save()


class Command(BaseCommand):
    help = "Seed 42 demo events with schedules and local PNG covers."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        users = list(
            get_user_model().objects.filter(
                is_active=True, is_staff=False
            ).order_by("pk")[:5]
        )
        if not users:
            raise CommandError("Run seed_users first (active non-staff).")

        categories = list(Category.objects.order_by("pk")[:10])
        if not categories:
            raise CommandError("Run seed_categories first.")

        venues = list(
            Venue.objects.filter(
                is_active=True, capacity__gt=0
            ).order_by("pk")[:10]
        )
        if not venues:
            raise CommandError("Run seed_venues first (active venues).")

        now = timezone.now().replace(second=0, microsecond=0)
        created = 0
        for index in range(42):
            number = index + 1
            topic = TOPICS[index % len(TOPICS)]
            title = f"[EventSpace demo {number:02d}] {topic}"
            event = Event.objects.filter(title=title).first()

            if event is None:
                if number <= 20:
                    status = Event.Status.COMPLETED
                    day = -number
                elif number <= 40:
                    status = Event.Status.PUBLISHED
                    day = number - 20
                else:
                    status = Event.Status.DRAFT
                    day = number - 20

                venue = venues[index % len(venues)]
                event = Event(
                    title=title,
                    description=f"{topic} at {venue.name}.",
                    organizer=users[index % len(users)],
                    category=categories[index % len(categories)],
                    venue=venue,
                    starts_at=now + timedelta(days=day),
                    capacity=min(50, venue.capacity),
                    status=status,
                )
                event.full_clean()
                event.save()
                created += 1

            if not event.schedules.filter(title="Main session").exists():
                session = EventSchedule(
                    event=event,
                    title="Main session",
                    description=event.title,
                    starts_at=event.starts_at,
                    ends_at=event.starts_at + timedelta(hours=2),
                )
                session.full_clean()
                session.save()

            ensure_cover(event, number)

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created} events. Checked 42 demo events, "
                "schedules and covers."
            )
        )
