from datetime import timedelta

from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
)
from rest_framework.test import APIClient

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue

from .models import Registration, Ticket


class BaseRegistrationTestCase(TestCase):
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


class RegistrationTests(BaseRegistrationTestCase):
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


class RegistrationApiTests(BaseRegistrationTestCase):
    url = "/api/registrations/"

    def client_for(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def test_create_sets_user_and_ticket(self) -> None:
        response = self.client_for(self.user).post(
            self.url, {"event": self.event.id}, format="json"
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        registration = Registration.objects.get(pk=response.data["id"])
        self.assertEqual(registration.user, self.user)
        self.assertEqual(response.data["ticket"]["status"], Ticket.Status.VALID)

    def test_other_user_cannot_see_or_cancel(self) -> None:
        registration = Registration.objects.create(user=self.user, event=self.event)
        other = self.client_for(self.other_user)
        detail = f"{self.url}{registration.id}/"

        self.assertEqual(other.get(detail).status_code, HTTP_404_NOT_FOUND)
        self.assertEqual(other.post(f"{detail}cancel/").status_code, HTTP_404_NOT_FOUND)

    def test_cancel_voids_ticket(self) -> None:
        registration = Registration.objects.create(user=self.user, event=self.event)
        response = self.client_for(self.user).post(f"{self.url}{registration.id}/cancel/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        registration.ticket.refresh_from_db()
        self.assertEqual(registration.ticket.status, Ticket.Status.VOID)

    def test_check_in_only_by_organizer(self) -> None:
        registration = Registration.objects.create(user=self.user, event=self.event)
        check_in = f"{self.url}tickets/check-in/"
        data = {"code": registration.ticket.code}

        response = self.client_for(self.user).post(check_in, data, format="json")
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

        response = self.client_for(self.organizer).post(check_in, data, format="json")
        self.assertEqual(response.status_code, HTTP_200_OK)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Registration.Status.ATTENDED)
