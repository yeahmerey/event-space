from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from apps.categories.models import Category
from apps.events.models import Event, EventSchedule
from apps.registrations.models import Registration
from apps.venues.models import Venue

if settings.ROOT_URLCONF != "settings.events_demo_urls":
    raise RuntimeError("Use EVENT_ENV_ID=events_demo for demo fixtures.")

now = timezone.now()
suffix = now.strftime("%Y%m%d%H%M%S%f")
password = get_random_string(20)
user_model = get_user_model()

with transaction.atomic():
    organizer = user_model(
        email=f"organizer-{suffix}@example.test",
        first_name="Demo",
        last_name="Organizer",
    )
    organizer.set_password(password)
    organizer.save()

    guest = user_model(
        email=f"guest-{suffix}@example.test",
        first_name="Demo",
        last_name="Guest",
    )
    guest.set_password(password)
    guest.save()

    category = Category.objects.create(
        name=f"Demo Technology {suffix}",
        slug=f"demo-technology-{suffix}",
    )
    venue = Venue.objects.create(
        name=f"KBTU Demo Hall {suffix}",
        address="Tole Bi 59",
        city="Almaty",
        capacity=50,
    )

    event_fields = {
        "description": "Events Endterm recording",
        "organizer": organizer,
        "category": category,
        "venue": venue,
        "capacity": 20,
        "status": Event.Status.PUBLISHED,
    }

    demo_event = Event.objects.create(
        title="Demo conference",
        starts_at=now + timedelta(days=1),
        **event_fields,
    )
    Registration.objects.create(
        user=guest, event=demo_event,
        status=Registration.Status.ACTIVE,
    )

    past_event = Event.objects.create(
        title="Past conference",
        starts_at=now - timedelta(hours=2),
        **event_fields,
    )
    EventSchedule.objects.create(
        event=past_event,
        title="Closing session",
        starts_at=past_event.starts_at,
        ends_at=now - timedelta(hours=1),
    )

print(f"Organizer email: {organizer.email}")
print(f"Guest email: {guest.email}")
print(f"Password for both accounts: {password}")
print(f"category_id: {category.pk}")
print(f"venue_id: {venue.pk}")
print(f"Event ID for cancellation: {demo_event.pk}")
print(f"Past event ID for Beat: {past_event.pk}")

starts_at = now + timedelta(days=2)
ends_at = starts_at + timedelta(hours=1)

print(f"starts_at for Postman: {starts_at.isoformat()}")
print(f"ends_at for Postman: {ends_at.isoformat()}")
