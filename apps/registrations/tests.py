from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_400_BAD_REQUEST,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
)
from rest_framework.test import APIClient

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils import timezone, translation

from apps.abstracts import helpers
from apps.auths.models import User
from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue

from . import tasks
from .caches import free_seats_key, get_free_seats
from .models import Registration, Ticket
from .tasks import (
    send_cancellation_email,
    send_event_reminders,
    send_ticket_email,
)

TEST_CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}


@override_settings(CACHES=TEST_CACHES)
class BaseRegistrationTestCase(TestCase):
    def setUp(self) -> None:
        cache.clear()
        for task in ("send_ticket_email", "send_cancellation_email"):
            patcher = patch(f"apps.registrations.views.{task}.delay")
            setattr(self, f"{task}_delay", patcher.start())
            self.addCleanup(patcher.stop)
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

    def client_for(self, user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client


class RegistrationTests(BaseRegistrationTestCase):
    def test_ticket_is_created_with_registration(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )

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
    url = "/api/registrations/v1/"

    def test_create_sets_user_and_ticket(self) -> None:
        response = self.client_for(self.user).post(
            self.url, {"event": self.event.id}, format="json"
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        registration = Registration.objects.get(pk=response.data["id"])
        self.assertEqual(registration.user, self.user)
        self.assertEqual(
            response.data["ticket"]["status"], Ticket.Status.VALID
        )

    def test_other_user_cannot_see_or_cancel(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        other = self.client_for(self.other_user)
        detail = f"{self.url}{registration.id}/"

        self.assertEqual(other.get(detail).status_code, HTTP_404_NOT_FOUND)
        self.assertEqual(
            other.post(f"{detail}cancel/").status_code, HTTP_404_NOT_FOUND
        )

    def test_cancel_voids_ticket(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        response = self.client_for(self.user).post(
            f"{self.url}{registration.id}/cancel/"
        )

        self.assertEqual(response.status_code, HTTP_200_OK)
        registration.ticket.refresh_from_db()
        self.assertEqual(registration.ticket.status, Ticket.Status.VOID)

    def test_check_in_only_by_organizer(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        check_in = f"{self.url}tickets/check-in/"
        data = {"code": registration.ticket.code}

        response = self.client_for(self.user).post(
            check_in, data, format="json"
        )
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

        response = self.client_for(self.organizer).post(
            check_in, data, format="json"
        )
        self.assertEqual(response.status_code, HTTP_200_OK)
        registration.refresh_from_db()
        self.assertEqual(registration.status, Registration.Status.ATTENDED)


class FreeSeatsCacheTests(BaseRegistrationTestCase):
    url = "/api/registrations/v1/"

    def test_free_seats_are_cached(self) -> None:
        self.assertEqual(get_free_seats(self.event.id)["free_seats"], 1)
        self.assertEqual(
            cache.get(free_seats_key(self.event.id))["free_seats"], 1
        )

    def test_free_seats_endpoint(self) -> None:
        response = APIClient().get(
            f"{self.url}free-seats/", {"event": self.event.id}
        )

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.data["free_seats"], 1)

    def test_registration_and_cancel_reset_cache(self) -> None:
        get_free_seats(self.event.id)
        client = self.client_for(self.user)

        response = client.post(
            self.url, {"event": self.event.id}, format="json"
        )
        self.assertIsNone(cache.get(free_seats_key(self.event.id)))
        self.assertEqual(get_free_seats(self.event.id)["free_seats"], 0)

        client.post(f"{self.url}{response.data['id']}/cancel/")
        self.assertIsNone(cache.get(free_seats_key(self.event.id)))
        self.assertEqual(get_free_seats(self.event.id)["free_seats"], 1)

    def test_registration_is_throttled(self) -> None:
        client = self.client_for(self.user)
        for _ in range(5):
            client.post(self.url, {"event": self.event.id}, format="json")

        response = client.post(
            self.url, {"event": self.event.id}, format="json"
        )
        self.assertEqual(response.status_code, HTTP_429_TOO_MANY_REQUESTS)


class RegistrationTaskTests(BaseRegistrationTestCase):
    def test_ticket_email_is_queued_after_registration(self) -> None:
        client = APIClient()
        client.force_authenticate(user=self.user)
        response = client.post(
            "/api/registrations/v1/", {"event": self.event.id}, format="json"
        )

        self.send_ticket_email_delay.assert_called_once_with(
            response.data["id"]
        )

    def test_cancellation_email_is_queued_after_cancel(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        client = APIClient()
        client.force_authenticate(user=self.user)
        client.post(f"/api/registrations/v1/{registration.id}/cancel/")

        self.send_cancellation_email_delay.assert_called_once_with(
            registration.id
        )

    def test_ticket_email_contains_code(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        send_ticket_email(registration.id)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn(registration.ticket.code, mail.outbox[0].body)

    def test_cancellation_email(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        send_cancellation_email(registration.id)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("cancelled", mail.outbox[0].subject)

    def test_reminders_only_for_tomorrow_active(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            starts_at=timezone.now() + timedelta(days=1)
        )
        Registration.objects.create(user=self.user, event=self.event)
        Registration.objects.create(
            user=self.other_user,
            event=self.event,
            status=Registration.Status.CANCELLED,
        )
        send_event_reminders()

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])


class RegistrationTranslationTests(BaseRegistrationTestCase):
    def test_status_labels_are_translated(self) -> None:
        with translation.override("ru"):
            self.assertEqual(
                str(Registration.Status.CANCELLED.label), "Отменена"
            )
        with translation.override("kk"):
            self.assertEqual(str(Ticket.Status.VALID.label), "Жарамды")

    def test_validation_error_is_translated(self) -> None:
        self.event.status = Event.Status.DRAFT
        self.event.save()
        registration = Registration(user=self.user, event=self.event)

        with translation.override("ru"):
            with self.assertRaises(ValidationError) as error:
                registration.full_clean()

            self.assertIn(
                "Зарегистрироваться можно только на опубликованные события.",
                error.exception.message_dict["event"],
            )

    def test_ticket_email_is_translated(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )

        with patch(
            "apps.registrations.tasks.user_language", return_value="kk"
        ):
            send_ticket_email(registration.id)

        self.assertIn("билетіңіз", mail.outbox[0].subject)
        self.assertIn(registration.ticket.code, mail.outbox[0].body)

    def test_tasks_use_shared_language_helper(self) -> None:
        self.assertIs(tasks.user_language, helpers.user_language)

    def test_email_in_preferred_language(self) -> None:
        self.user.preferred_language = "ru"
        self.user.save()
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )

        send_ticket_email(registration.id)

        self.assertIn("Ваш билет", mail.outbox[0].subject)


class RegistrationSerializerFilterTests(BaseRegistrationTestCase):
    """Separate serializers and filters."""

    url = "/api/registrations/v1/"

    def test_list_uses_short_serializer(self) -> None:
        Registration.objects.create(user=self.user, event=self.event)
        response = self.client_for(self.user).get(self.url)

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            set(response.data["results"][0]),
            {"id", "event", "status", "created_at"},
        )

    def test_create_ignores_status_from_user(self) -> None:
        response = self.client_for(self.user).post(
            self.url,
            {"event": self.event.id, "status": "attended"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.data["status"], Registration.Status.ACTIVE)

    def test_filter_by_status(self) -> None:
        Registration.objects.create(
            user=self.user,
            event=self.event,
            status=Registration.Status.CANCELLED,
        )
        client = self.client_for(self.user)

        response = client.get(self.url, {"status": "cancelled"})
        self.assertEqual(response.data["count"], 1)
        response = client.get(self.url, {"status": "active"})
        self.assertEqual(response.data["count"], 0)

    def test_bad_filter_returns_400(self) -> None:
        response = self.client_for(self.user).get(self.url, {"event": "abc"})
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_tickets_filter_by_event(self) -> None:
        Registration.objects.create(user=self.user, event=self.event)
        client = self.client_for(self.user)
        tickets_url = f"{self.url}tickets/"

        response = client.get(tickets_url, {"event": self.event.id})
        self.assertEqual(response.data["count"], 1)
        response = client.get(tickets_url, {"event": self.event.id + 1})
        self.assertEqual(response.data["count"], 0)

    def test_ticket_patch_changes_only_status(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        ticket = registration.ticket
        response = self.client_for(self.organizer).patch(
            f"{self.url}tickets/{ticket.id}/",
            {"status": "void", "code": "HACKED"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_200_OK)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.VOID)
        self.assertNotEqual(ticket.code, "HACKED")


class RegistrationQueryTests(BaseRegistrationTestCase):
    """Nested fields and number of SQL queries."""

    url = "/api/registrations/v1/"

    def setUp(self) -> None:
        super().setUp()
        self.event.capacity = 5
        self.event.save()
        user_model = get_user_model()
        for number in range(3):
            user = user_model.objects.create(
                email=f"guest{number}@example.com"
            )
            Registration.objects.create(user=user, event=self.event)
        self.staff = user_model.objects.create(
            email="staff@example.com", is_staff=True
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.staff)

    def test_list_has_nested_event(self) -> None:
        response = self.client.get(self.url)

        event = response.data["results"][0]["event"]
        self.assertEqual(event["title"], self.event.title)
        self.assertEqual(event["venue"], "KBTU Hall")

    def test_list_queries_do_not_grow(self) -> None:
        with self.assertNumQueries(2):
            self.client.get(self.url)

    def test_tickets_list_queries_do_not_grow(self) -> None:
        with self.assertNumQueries(2):
            self.client.get(f"{self.url}tickets/")

    def test_free_seats_is_one_query_then_cached(self) -> None:
        with self.assertNumQueries(1):
            response = self.client.get(
                f"{self.url}free-seats/", {"event": self.event.id}
            )
        self.assertEqual(response.data["free_seats"], 2)
        with self.assertNumQueries(0):
            self.client.get(f"{self.url}free-seats/", {"event": self.event.id})

    def test_free_seats_unknown_event_is_404(self) -> None:
        response = self.client.get(
            f"{self.url}free-seats/", {"event": self.event.id + 100}
        )
        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)


class RegistrationPaginationTests(BaseRegistrationTestCase):
    """Paginator in registrations, my and tickets."""

    url = "/api/registrations/v1/"

    def setUp(self) -> None:
        super().setUp()
        for number in range(12):
            Registration.objects.create(
                user=self.user, event=self.event_copy(number)
            )

    def event_copy(self, number: int) -> Event:
        return Event.objects.create(
            title=f"Event {number}",
            description="Copy",
            organizer=self.organizer,
            category=self.event.category,
            venue=self.event.venue,
            starts_at=self.event.starts_at,
            capacity=5,
            status=Event.Status.PUBLISHED,
        )

    def test_list_is_paginated(self) -> None:
        response = self.client_for(self.user).get(self.url, {"page_size": 5})

        self.assertEqual(response.data["count"], 12)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNotNone(response.data["next"])

    def test_second_page(self) -> None:
        response = self.client_for(self.user).get(
            self.url, {"page_size": 5, "page": 3}
        )
        self.assertEqual(len(response.data["results"]), 2)
        self.assertIsNone(response.data["next"])

    def test_my_is_paginated(self) -> None:
        response = self.client_for(self.user).get(
            f"{self.url}my/", {"page_size": 5}
        )
        self.assertEqual(response.data["count"], 12)
        self.assertEqual(len(response.data["results"]), 5)

    def test_tickets_are_paginated(self) -> None:
        response = self.client_for(self.user).get(
            f"{self.url}tickets/", {"page_size": 5, "page": 2}
        )
        self.assertEqual(response.data["count"], 12)
        self.assertEqual(len(response.data["results"]), 5)


class SeedRegistrationsTests(BaseRegistrationTestCase):
    """python manage.py seed_registrations."""

    def setUp(self) -> None:
        super().setUp()
        user_model = get_user_model()
        for number in range(6):
            user_model.objects.create(
                email=f"seed{number}@example.com",
                first_name="Seed",
                last_name=f"User {number}",
            )
        self.past_event = Event.objects.create(
            title="Past Meetup",
            description="Completed",
            organizer=self.organizer,
            category=self.event.category,
            venue=self.event.venue,
            starts_at=timezone.now() - timedelta(days=3),
            capacity=3,
            status=Event.Status.COMPLETED,
        )

    def seed(self, count: int = 20) -> None:
        call_command("seed_registrations", count=count, stdout=StringIO())

    def test_creates_registrations_with_tickets(self) -> None:
        self.seed()
        self.assertGreater(Registration.objects.count(), 0)
        self.assertEqual(Ticket.objects.count(), Registration.objects.count())

    def test_capacity_is_respected(self) -> None:
        self.seed()
        for event in (self.event, self.past_event):
            taken = event.registrations.exclude(
                status=Registration.Status.CANCELLED
            ).count()
            self.assertLessEqual(taken, event.capacity)

    def test_statuses_match_events_and_tickets(self) -> None:
        self.seed()
        past = Registration.objects.filter(event=self.past_event)
        self.assertFalse(past.filter(status=Registration.Status.ACTIVE))
        future = Registration.objects.filter(event=self.event)
        self.assertFalse(future.filter(status=Registration.Status.ATTENDED))

        expected = {
            Registration.Status.ACTIVE: Ticket.Status.VALID,
            Registration.Status.ATTENDED: Ticket.Status.USED,
            Registration.Status.CANCELLED: Ticket.Status.VOID,
        }
        for registration in Registration.objects.select_related("ticket"):
            self.assertEqual(
                registration.ticket.status, expected[registration.status]
            )

    def test_second_run_makes_no_duplicates(self) -> None:
        self.seed()
        self.seed()
        pairs = Registration.objects.values_list("user_id", "event_id")
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_no_events_is_error(self) -> None:
        Event.objects.all().delete()
        with self.assertRaises(CommandError):
            self.seed()


class RegistrationAdminTranslationTests(BaseRegistrationTestCase):
    """admin titles and API errors in ru and kk."""

    url = "/api/registrations/v1/"

    def test_admin_fieldset_titles(self) -> None:
        model_admin = admin.site._registry[Ticket]
        with translation.override("ru"):
            self.assertEqual(str(model_admin.fieldsets[0][0]), "Билет")
        with translation.override("kk"):
            self.assertEqual(str(model_admin.fieldsets[1][0]), "Күндер")

    def test_free_seats_404_in_kazakh(self) -> None:
        response = APIClient().get(
            f"{self.url}free-seats/",
            {"event": self.event.id + 100},
            HTTP_ACCEPT_LANGUAGE="kk",
        )
        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
        self.assertEqual(
            str(response.data["detail"]), "Жарияланған іс-шара табылмады."
        )

    def test_ticket_permission_error_in_russian(self) -> None:
        registration = Registration.objects.create(
            user=self.user, event=self.event
        )
        client = APIClient()
        client.force_authenticate(user=self.user)
        response = client.patch(
            f"{self.url}tickets/{registration.ticket.id}/",
            {"status": "void"},
            format="json",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.assertIn("организатор", str(response.data["detail"]))
