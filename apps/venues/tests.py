from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone, translation
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
)
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.auths.caches import PreferredLanguageCacheAccessor
from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue


# VenueViewSet uses cache.delete_pattern(), which only django-redis provides,
# so these tests need Redis. A separate DB keeps the dev cache untouched.
TEST_CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}/15",
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    },
}

LIST_URL = "/api/venues/v1/"


def detail_url(pk: int) -> str:
    return f"{LIST_URL}{pk}/"


def create_user(email: str, is_staff: bool = False, language: str = "en"):
    user = get_user_model()(
        email=email,
        first_name="Test",
        last_name="User",
        is_staff=is_staff,
        preferred_language=language,
    )
    user.set_password("password123")
    user.save()
    return user


@override_settings(CACHES=TEST_CACHES)
class BaseVenueTestCase(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)

        patcher = patch(
            "apps.venues.views.notify_organizers_venue_deactivated.delay")
        self.notify_delay = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = APIClient()
        self.staff = create_user("staff@example.com", is_staff=True)
        self.user = create_user("user@example.com")

        self.almaty = Venue.objects.create(
            name="Palace", address="Abay 1", city="Almaty", capacity=500,
        )
        self.astana = Venue.objects.create(
            name="Arena", address="Kabanbay 2", city="Astana", capacity=1000,
        )
        self.inactive = Venue.objects.create(
            name="Old Hall", address="Tole bi 3", city="Almaty",
            capacity=100, is_active=False,
        )

    def create_event(self, venue: Venue, days: int = 3, **kwargs) -> Event:
        category, _ = Category.objects.get_or_create(name="Music")
        return Event.objects.create(
            title=kwargs.pop("title", "Concert"),
            description="Event description",
            organizer=self.staff,
            category=category,
            venue=venue,
            starts_at=timezone.now() + timedelta(days=days),
            capacity=50,
            status=kwargs.pop("status", Event.Status.PUBLISHED),
        )


class VenueModelTests(BaseVenueTestCase):
    def test_str_contains_name_and_city(self) -> None:
        self.assertEqual(str(self.almaty), "Palace, Almaty")

    def test_ordering_by_city_then_name(self) -> None:
        names = list(Venue.objects.values_list("name", flat=True))
        self.assertEqual(names, ["Old Hall", "Palace", "Arena"])


class VenueReadTests(BaseVenueTestCase):
    def test_anonymous_sees_only_active_venues(self) -> None:
        response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            {v["name"] for v in response.data["results"]}, {"Palace", "Arena"},
        )

    def test_regular_user_sees_only_active_venues(self) -> None:
        self.client.force_authenticate(self.user)
        self.assertEqual(len(self.client.get(LIST_URL).data["results"]), 2)

    def test_staff_sees_inactive_venues(self) -> None:
        self.client.force_authenticate(self.staff)
        self.assertEqual(len(self.client.get(LIST_URL).data["results"]), 3)

    def test_filter_by_city_is_case_insensitive(self) -> None:
        response = self.client.get(LIST_URL, {"city": "aLmAtY"})
        self.assertEqual(
            [v["name"] for v in response.data["results"]], ["Palace"],
        )

    def test_filter_by_unknown_city_returns_empty_list(self) -> None:
        response = self.client.get(LIST_URL, {"city": "Paris"})
        self.assertEqual(response.data["results"], [])

    def test_retrieve_active_venue(self) -> None:
        response = self.client.get(detail_url(self.almaty.pk))

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.data["capacity"], 500)

    def test_inactive_venue_hidden_from_public(self) -> None:
        response = self.client.get(detail_url(self.inactive.pk))
        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_inactive_venue_visible_to_staff(self) -> None:
        self.client.force_authenticate(self.staff)
        response = self.client.get(detail_url(self.inactive.pk))
        self.assertEqual(response.status_code, HTTP_200_OK)

    def test_events_action_returns_upcoming_published_events(self) -> None:
        self.create_event(self.almaty, days=5, title="Later")
        self.create_event(self.almaty, days=1, title="Sooner")
        self.create_event(self.almaty, title="Draft",
                          status=Event.Status.DRAFT)
        self.create_event(self.almaty, days=-1, title="Past")

        response = self.client.get(f"{detail_url(self.almaty.pk)}events/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            [e["title"] for e in response.data["results"]],
            ["Sooner", "Later"],
        )


class VenuePermissionTests(BaseVenueTestCase):
    payload = {
        "name": "New Hall",
        "address": "Satpayev 5",
        "city": "Almaty",
        "capacity": 200,
    }

    def test_anonymous_cannot_create(self) -> None:
        response = self.client.post(LIST_URL, self.payload)
        self.assertIn(
            response.status_code, (HTTP_401_UNAUTHORIZED, HTTP_403_FORBIDDEN),
        )

    def test_regular_user_cannot_create_update_delete(self) -> None:
        self.client.force_authenticate(self.user)
        url = detail_url(self.almaty.pk)

        self.assertEqual(
            self.client.post(LIST_URL, self.payload).status_code,
            HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.patch(url, {"capacity": 1}).status_code,
            HTTP_403_FORBIDDEN,
        )
        self.assertEqual(self.client.delete(
            url).status_code, HTTP_403_FORBIDDEN)
        self.assertTrue(Venue.objects.filter(pk=self.almaty.pk).exists())

    def test_regular_user_cannot_deactivate(self) -> None:
        self.client.force_authenticate(self.user)

        response = self.client.post(f"{detail_url(self.almaty.pk)}deactivate/")

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)
        self.almaty.refresh_from_db()
        self.assertTrue(self.almaty.is_active)
        self.notify_delay.assert_not_called()


class VenueWriteTests(BaseVenueTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.client.force_authenticate(self.staff)

    def test_staff_can_create(self) -> None:
        response = self.client.post(
            LIST_URL,
            {"name": "Hall", "address": "Satpayev 5",
                "city": "Almaty", "capacity": 200},
            format="json",
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        # With JSON the model default (True) applies. With form data DRF
        # treats a missing checkbox as False.
        self.assertTrue(response.data["is_active"])
        self.assertIsNotNone(response.data["created_at"])

    def test_capacity_must_be_positive(self) -> None:
        response = self.client.post(
            LIST_URL,
            {"name": "Hall", "address": "Satpayev 5",
                "city": "Almaty", "capacity": 0},
        )

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        self.assertIn("capacity", response.data)

    def test_required_fields(self) -> None:
        response = self.client.post(LIST_URL, {})

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        for field in ("name", "address", "city", "capacity"):
            self.assertIn(field, response.data)

    def test_duplicate_location_is_rejected(self) -> None:
        response = self.client.post(
            LIST_URL,
            {"name": "Palace", "address": "Abay 1",
                "city": "Almaty", "capacity": 10},
        )

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        self.assertEqual(Venue.objects.filter(name="Palace").count(), 1)

    def test_staff_can_update(self) -> None:
        response = self.client.patch(
            detail_url(self.almaty.pk), {"capacity": 600})

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.almaty.refresh_from_db()
        self.assertEqual(self.almaty.capacity, 600)

    def test_staff_can_delete_unused_venue(self) -> None:
        response = self.client.delete(detail_url(self.astana.pk))

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertFalse(Venue.objects.filter(pk=self.astana.pk).exists())

    def test_staff_can_deactivate(self) -> None:
        response = self.client.post(f"{detail_url(self.almaty.pk)}deactivate/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            response.data["detail"], "Venue 'Palace' has been deactivated.",
        )
        self.almaty.refresh_from_db()
        self.assertFalse(self.almaty.is_active)
        self.notify_delay.assert_called_once_with(self.almaty.pk)

    def test_create_is_throttled(self) -> None:
        statuses = [
            self.client.post(
                LIST_URL,
                {"name": f"Hall {i}", "address": "Addr",
                    "city": "Almaty", "capacity": 10},
            ).status_code
            for i in range(11)
        ]

        self.assertEqual(statuses[:10], [HTTP_201_CREATED] * 10)
        self.assertEqual(statuses[10], HTTP_429_TOO_MANY_REQUESTS)


class VenueCacheTests(BaseVenueTestCase):
    def test_cache_key_depends_on_user_type_and_city(self) -> None:
        response = self.client.get(LIST_URL, {"city": "Almaty"})
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(cache.keys("venues_list:*")), 1)

        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(cache.keys("venues_list:*")), 2)

        self.client.force_authenticate(self.staff)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(cache.keys("venues_list:*")), 3)

    def test_list_is_served_from_cache(self) -> None:
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertTrue(cache.keys("venues_list:*"))

        Venue.objects.create(
            name="Direct",
            address="A",
            city="Almaty",
            capacity=5,
        )

        cached_response = self.client.get(LIST_URL)
        self.assertEqual(cached_response.status_code, HTTP_200_OK)
        self.assertEqual(cached_response.data, response.data)
        self.assertEqual(len(cached_response.data["results"]), 2)

    def test_public_and_staff_caches_do_not_leak(self) -> None:
        self.client.force_authenticate(self.staff)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            {v["name"] for v in response.data["results"]},
            {"Palace", "Arena", "Old Hall"},
        )

        self.client.force_authenticate(None)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            {v["name"] for v in response.data["results"]},
            {"Palace", "Arena"},
        )

    def test_write_operations_invalidate_all_list_caches(self) -> None:
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        response = self.client.get(LIST_URL, {"city": "Almaty"})
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(cache.keys("venues_list:*")), 2)

        self.client.force_authenticate(self.staff)
        response = self.client.post(
            f"{detail_url(self.almaty.pk)}deactivate/"
        )

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(cache.keys("venues_list:*"), [])

        self.client.force_authenticate(None)
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(
            [v["name"] for v in response.data["results"]],
            ["Arena"],
        )


class VenueTranslationTests(BaseVenueTestCase):
    def test_model_metadata_is_translated(self) -> None:
        expected = {
            "en": ("Venue", "Venues", "Capacity", "Is active", "Venues"),
            "ru": (
                "Площадка", "Площадки", "Вместимость", "Активна", "Площадки",
            ),
            "kk": ("Алаң", "Алаңдар", "Сыйымдылығы", "Белсенді", "Алаңдар"),
        }
        meta = Venue._meta
        config = apps.get_app_config("venues")

        for language, labels in expected.items():
            with self.subTest(language=language), \
                    translation.override(language):
                self.assertEqual(
                    (
                        str(meta.verbose_name),
                        str(meta.verbose_name_plural),
                        str(meta.get_field("capacity").verbose_name),
                        str(meta.get_field("is_active").verbose_name),
                        str(config.verbose_name),
                    ),
                    labels,
                )

    def test_deactivate_message_uses_accept_language(self) -> None:
        self.client.force_authenticate(self.staff)

        response = self.client.post(
            f"{detail_url(self.almaty.pk)}deactivate/",
            HTTP_ACCEPT_LANGUAGE="ru",
        )

        self.assertEqual(response.data["detail"],
                         "Площадка «Palace» деактивирована.")
        self.assertEqual(response["Content-Language"], "ru")

    def test_preferred_language_from_jwt_overrides_accept_language(
        self,
    ) -> None:
        staff = create_user("kk@example.com", is_staff=True, language="kk")
        token = RefreshToken.for_user(staff).access_token

        response = self.client.post(
            f"{detail_url(self.almaty.pk)}deactivate/",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_ACCEPT_LANGUAGE="ru",
        )

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.data["detail"], "«Palace» алаңы өшірілді.")
        self.assertEqual(response["Content-Language"], "kk")
        self.assertEqual(PreferredLanguageCacheAccessor.get(staff.pk), "kk")

    def test_preferred_language_is_read_from_cache(self) -> None:
        staff = create_user("cached@example.com", is_staff=True, language="en")
        PreferredLanguageCacheAccessor.set(staff.pk, "ru")
        token = RefreshToken.for_user(staff).access_token

        response = self.client.post(
            f"{detail_url(self.almaty.pk)}deactivate/",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        self.assertEqual(response.data["detail"],
                         "Площадка «Palace» деактивирована.")

    def test_invalid_token_falls_back_to_accept_language(self) -> None:
        response = self.client.get(
            LIST_URL,
            HTTP_AUTHORIZATION="Bearer invalid-token",
            HTTP_ACCEPT_LANGUAGE="kk",
        )

        # DRF rejects the token itself; the middleware must not crash.
        self.assertEqual(response.status_code, HTTP_401_UNAUTHORIZED)
        self.assertEqual(response["Content-Language"], "kk")

    def test_admin_changelist_uses_preferred_language(self) -> None:
        admin = create_user("admin@example.com", is_staff=True, language="kk")
        admin.is_superuser = True
        admin.save()
        self.client.force_login(admin)

        response = self.client.get("/admin/venues/venue/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertContains(response, "Алаңдар")
        self.assertContains(response, "Сыйымдылығы")
