from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import include, path, reverse
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory

from apps.categories.models import Category
from apps.registrations.models import Registration
from apps.venues.models import Venue

from .models import Event, EventImage, EventSchedule
from .serializers import EventListSerializer
from .tasks import complete_past_events
from .views import EventViewSet

urlpatterns = [
    path("api/", include("apps.events.urls")),
    path("events/", include("apps.events.html_urls")),
]


@override_settings(
    ROOT_URLCONF=__name__,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        },
    },
)
class EventTests(TestCase):
    def setUp(self) -> None:
        user_model = get_user_model()

        self.organizer = user_model(
            email="organizer@example.com",
            first_name="Test",
            last_name="Organizer",
        )
        self.organizer.set_password("TestPassword123!")
        self.organizer.save()

        self.category = Category.objects.create(
            name="Technology",
            slug="technology",
        )

        self.venue = Venue.objects.create(
            name="KBTU Conference Hall",
            address="Tole Bi 59",
            city="Almaty",
            capacity=200,
        )

        self.event = Event.objects.create(
            title="AI Conference",
            description="Artificial Intelligence Conference",
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            starts_at=timezone.now() + timedelta(days=7),
            capacity=100,
            status=Event.Status.PUBLISHED,
        )

    def test_event_creation(self) -> None:
        self.assertEqual(self.event.title, "AI Conference")
        self.assertEqual(self.event.category, self.category)

    def test_venue_capacity_validation(self) -> None:
        self.event.capacity = 300

        with self.assertRaises(ValidationError):
            self.event.full_clean()

    def test_event_list(self) -> None:
        response = self.client.get(reverse("events:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AI Conference")

    def test_anonymous_cannot_create_event(self) -> None:
        response = self.client.get(reverse("events:create"))

        self.assertEqual(response.status_code, 302)

    def test_other_user_cannot_edit_event(self) -> None:
        user_model = get_user_model()
        other_user = user_model(
            email="other@example.com",
            first_name="Other",
            last_name="User",
        )
        other_user.set_password("OtherPassword123!")
        other_user.save()

        self.client.force_login(other_user)
        url = reverse("events:update", kwargs={"pk": self.event.pk})

        response = self.client.get(url)

        self.assertEqual(response.status_code, 403)

    def test_schedule_validation(self) -> None:
        start = timezone.now()

        schedule = EventSchedule(
            event=self.event,
            title="Opening",
            starts_at=start,
            ends_at=start - timedelta(hours=1),
        )

        with self.assertRaises(ValidationError):
            schedule.full_clean()

    def test_event_image(self) -> None:
        image = EventImage.objects.create(
            event=self.event,
            image="events/images/test.jpg",
            caption="Conference Photo",
        )

        self.assertEqual(image.event, self.event)
        self.assertEqual(self.event.images.count(), 1)

    def test_api_guest_cannot_edit_published_event(self) -> None:
        user_model = get_user_model()
        guest = user_model.objects.create(
            email="guest@example.com",
            first_name="Test",
            last_name="Guest",
        )

        client = APIClient()
        client.force_authenticate(user=guest)
        url = reverse("events-api:event-detail", args=[self.event.pk])

        response = client.patch(url, {"capacity": 150}, format="json")

        self.assertEqual(response.status_code, 403)
        self.event.refresh_from_db()
        self.assertEqual(self.event.capacity, 100)

    def test_api_draft_is_hidden_from_anonymous_user(self) -> None:
        self.event.status = Event.Status.DRAFT
        self.event.save(update_fields=["status"])
        url = reverse("events-api:event-detail", args=[self.event.pk])

        response = APIClient().get(url)

        self.assertEqual(response.status_code, 404)

    def test_api_rejects_capacity_above_venue_limit(self) -> None:
        client = APIClient()
        client.force_authenticate(user=self.organizer)
        url = reverse("events-api:event-detail", args=[self.event.pk])

        response = client.patch(url, {"capacity": 300}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("capacity", response.data)

    def test_api_organizer_can_publish_draft(self) -> None:
        self.event.status = Event.Status.DRAFT
        self.event.save(update_fields=["status"])

        client = APIClient()
        client.force_authenticate(user=self.organizer)
        url = reverse("events-api:event-publish", args=[self.event.pk])

        response = client.post(url)

        self.assertEqual(response.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.PUBLISHED)

    def test_api_sixth_create_request_is_throttled(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)

        client = APIClient()
        client.force_authenticate(user=self.organizer)
        url = reverse("events-api:event-list")
        payload = {
            "title": "Rate limit demo",
            "description": "API test",
            "category": self.category.pk,
            "venue": self.venue.pk,
            "starts_at": self.event.starts_at.isoformat(),
            "capacity": 20,
        }

        for _ in range(5):
            response = client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 201, response.data)

        response = client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "60")

    def test_event_list_data_loads_in_one_query(self) -> None:
        Registration.objects.create(
            user=self.organizer,
            event=self.event,
            status=Registration.Status.ACTIVE,
        )

        view = EventViewSet()
        view.action_map = {"get": "list"}
        view.kwargs = {}
        request = APIRequestFactory().get(reverse("events-api:event-list"))
        view.request = view.initialize_request(request)

        with self.assertNumQueries(1):
            data = EventListSerializer(
                view.get_queryset(),
                many=True,
            ).data

        self.assertEqual(len(data), 1)
        item = data[0]
        self.assertEqual(item["category"]["id"], self.category.pk)
        self.assertEqual(item["venue"]["id"], self.venue.pk)
        self.assertEqual(item["organizer"]["id"], self.organizer.pk)
        self.assertEqual(item["registrations_count"], 1)
        self.assertEqual(item["free_seats"], self.event.capacity - 1)

    def test_past_event_without_schedule_is_completed(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            starts_at=timezone.now() - timedelta(days=1),
        )

        count = complete_past_events()

        self.assertEqual(count, 1)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, Event.Status.COMPLETED)

    def test_api_public_list_is_cached_and_invalidated(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)

        client = APIClient()
        url = reverse("events-api:event-list")

        first = client.get(url)
        self.assertEqual(first.status_code, 200)

        with self.assertNumQueries(0):
            second = client.get(url)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data, first.data)

        with self.captureOnCommitCallbacks(execute=True):
            self.event.title = "Updated Conference"
            self.event.save()

        third = client.get(url)
        self.assertEqual(
            third.data["results"][0]["title"], "Updated Conference",
        )

    def test_cached_counts_and_filter(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        client = APIClient()
        url = reverse("events-api:event-list")
        first = client.get(url).data["results"][0]
        self.assertEqual(first["registrations_count"], 0)
        self.assertEqual(client.get(url, {"venue": "x"}).status_code, 400)
        with self.captureOnCommitCallbacks(execute=True):
            Registration.objects.create(user=self.organizer, event=self.event)
        item = client.get(url).data["results"][0]
        self.assertEqual(item["free_seats"], self.event.capacity - 1)
