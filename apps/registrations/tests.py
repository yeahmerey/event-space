from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue

from .models import Registration, Ticket


class RegistrationTests(TestCase):
    def setUp(self) -> None:
        user_model = get_user_model()
        self.organizer = user_model.objects.create(
            email="organizer@example.com",
            first_name="Test",
            last_name="Organizer",
        )
        self.user = user_model.objects.create(
            email="user@example.com",
            first_name="Test",
            last_name="User",
        )
        self.other_user = user_model.objects.create(
            email="other@example.com",
            first_name="Other",
            last_name="User",
        )

        category = Category.objects.create(name="Technology")
        venue = Venue.objects.create(
            name="KBTU Hall",
            address="Tole Bi 59",
            city="Almaty",
            capacity=100,
        )
        self.event = Event.objects.create(
            title="AI Conference",
            description="Conference",
            organizer=self.organizer,
            category=category,
            venue=venue,
            starts_at=timezone.now() + timedelta(days=7),
            capacity=1,
            status=Event.Status.PUBLISHED,
        )

    def test_ticket_is_created_with_registration(self) -> None:
        registration = Registration.objects.create(user=self.user, event=self.event)

        ticket = Ticket.objects.get(registration=registration)
        self.assertEqual(ticket.status, Ticket.Status.VALID)
        self.assertEqual(len(ticket.code), 12)

    def test_cannot_register_for_draft_event(self) -> None:
        self.event.status = Event.Status.DRAFT
        self.event.save()

        registration = Registration(user=self.user, event=self.event)
        with self.assertRaises(ValidationError):
            registration.full_clean()

    def test_cannot_register_for_started_event(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            starts_at=timezone.now() - timedelta(hours=1)
        )
        self.event.refresh_from_db()

        registration = Registration(user=self.user, event=self.event)
        with self.assertRaises(ValidationError):
            registration.full_clean()

    def test_cannot_register_when_event_is_full(self) -> None:
        Registration.objects.create(user=self.user, event=self.event)

        registration = Registration(user=self.other_user, event=self.event)
        with self.assertRaises(ValidationError):
            registration.full_clean()

    def test_cancelled_registration_frees_seat(self) -> None:
        Registration.objects.create(
            user=self.user,
            event=self.event,
            status=Registration.Status.CANCELLED,
        )

        registration = Registration(user=self.other_user, event=self.event)
        registration.full_clean()
