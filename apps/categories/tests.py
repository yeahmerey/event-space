from datetime import timedelta
from unittest.mock import patch
from django.conf import settings

from django.apps import apps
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

from apps.categories.admin import CategoryAdmin
from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue


TEST_CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": (
            f"redis://{settings.REDIS_HOST}:"
            f"{settings.REDIS_PORT}/14"
        ),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    },
}

LIST_URL = "/api/categories/v1/"


def detail_url(pk: int) -> str:
    return f"{LIST_URL}{pk}/"


def create_user(email: str, is_staff: bool = False):
    user = get_user_model()(
        email=email,
        first_name="Test",
        last_name="User",
        is_staff=is_staff,
    )
    user.set_password("password123")
    user.save()
    return user


@override_settings(CACHES=TEST_CACHES)
class BaseCategoryTestCase(TestCase):
    def setUp(self) -> None:
        cache.clear()

        patcher = patch(
            "apps.categories.views.notify_organizers_new_category.delay"
        )
        self.notify_delay = patcher.start()
        self.addCleanup(patcher.stop)

        self.client = APIClient()
        self.staff = create_user("staff@example.com", is_staff=True)
        self.user = create_user("user@example.com")

        self.category = Category.objects.create(
            name="Music",
            description="Concerts and festivals",
        )

    def create_event(self, status=Event.Status.PUBLISHED, **kwargs) -> Event:
        venue = kwargs.pop("venue", None) or Venue.objects.create(
            name="Hall", address="Abay 1", city="Almaty", capacity=100,
        )
        return Event.objects.create(
            title=kwargs.pop("title", "Concert"),
            description="Event description",
            organizer=self.staff,
            category=self.category,
            venue=venue,
            starts_at=timezone.now() + timedelta(days=3),
            capacity=50,
            status=status,
        )


class CategoryModelTests(BaseCategoryTestCase):
    def test_slug_is_generated_from_name(self) -> None:
        category = Category.objects.create(name="Information Technology")
        self.assertEqual(category.slug, "information-technology")

    def test_explicit_slug_is_kept(self) -> None:
        category = Category.objects.create(name="Sport", slug="sports")
        self.assertEqual(category.slug, "sports")

    def test_str_returns_name(self) -> None:
        self.assertEqual(str(self.category), "Music")


class CategoryReadTests(BaseCategoryTestCase):
    def test_anonymous_can_list(self) -> None:
        response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            set(response.data["results"][0].keys()),
            {"id", "name", "slug", "description", "events_count"},
        )

    def test_anonymous_can_retrieve(self) -> None:
        response = self.client.get(detail_url(self.category.pk))

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.data["slug"], "music")

    def test_retrieve_missing_returns_404(self) -> None:
        response = self.client.get(detail_url(9999))
        self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)

    def test_events_action_returns_only_published(self) -> None:
        published = self.create_event(title="Published")
        self.create_event(
            status=Event.Status.DRAFT,
            title="Draft",
            venue=published.venue,
        )

        response = self.client.get(f"{detail_url(self.category.pk)}events/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        results = response.data["results"]
        self.assertEqual([e["title"] for e in results], ["Published"])
        self.assertEqual(results[0]["venue"]["name"], "Hall")

    def test_popular_reads_from_cache(self) -> None:
        self.assertEqual(self.client.get(f"{LIST_URL}popular/").data, [])

        cached = [
            {"id": 1, "name": "Music", "slug": "music", "event_count": 3}
        ]
        cache.set("popular_categories", cached)

        self.assertEqual(self.client.get(f"{LIST_URL}popular/").data, cached)


class CategoryPermissionTests(BaseCategoryTestCase):
    payload = {"name": "Theatre", "description": "Plays"}

    def test_anonymous_cannot_create(self) -> None:
        response = self.client.post(LIST_URL, self.payload)

        self.assertIn(
            response.status_code, (HTTP_401_UNAUTHORIZED, HTTP_403_FORBIDDEN),
        )
        self.assertFalse(Category.objects.filter(name="Theatre").exists())

    def test_regular_user_cannot_create(self) -> None:
        self.client.force_authenticate(self.user)

        response = self.client.post(LIST_URL, self.payload)

        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

    def test_regular_user_cannot_update_or_delete(self) -> None:
        self.client.force_authenticate(self.user)

        patch_response = self.client.patch(
            detail_url(self.category.pk), {"name": "Changed"},
        )
        delete_response = self.client.delete(detail_url(self.category.pk))

        self.assertEqual(patch_response.status_code, HTTP_403_FORBIDDEN)
        self.assertEqual(delete_response.status_code, HTTP_403_FORBIDDEN)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())


class CategoryWriteTests(BaseCategoryTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.client.force_authenticate(self.staff)

    def test_staff_can_create(self) -> None:
        response = self.client.post(
            LIST_URL, {"name": "Theatre", "description": "Plays"},
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.data["slug"], "theatre")
        self.notify_delay.assert_called_once_with(response.data["id"])

    def test_slug_is_read_only(self) -> None:
        response = self.client.post(
            LIST_URL, {"name": "Art", "slug": "custom-slug"},
        )

        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(response.data["slug"], "art")

    def test_create_requires_name(self) -> None:
        response = self.client.post(LIST_URL, {"description": "No name"})

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_create_rejects_duplicate_name(self) -> None:
        response = self.client.post(LIST_URL, {"name": "Music"})

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_create_rejects_too_long_name(self) -> None:
        response = self.client.post(LIST_URL, {"name": "x" * 101})
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_staff_can_update(self) -> None:
        response = self.client.patch(
            detail_url(self.category.pk), {"description": "Updated"},
        )

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.category.refresh_from_db()
        self.assertEqual(self.category.description, "Updated")

    def test_staff_can_delete_unused_category(self) -> None:
        response = self.client.delete(detail_url(self.category.pk))

        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)
        self.assertFalse(Category.objects.filter(pk=self.category.pk).exists())

    def test_cannot_delete_category_with_events(self) -> None:
        self.create_event()

        response = self.client.delete(detail_url(self.category.pk))

        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["detail"],
            "Cannot delete category because it is associated with "
            "existing events.",
        )
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_create_is_throttled(self) -> None:
        statuses = [
            self.client.post(LIST_URL, {"name": f"Category {i}"}).status_code
            for i in range(11)
        ]

        self.assertEqual(statuses[:10], [HTTP_201_CREATED] * 10)
        self.assertEqual(statuses[10], HTTP_429_TOO_MANY_REQUESTS)


class CategoryCacheTests(BaseCategoryTestCase):

    def test_list_is_served_from_cache(self) -> None:
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(cache.keys("categories_list:*"))

        Category.objects.create(
            name="Hidden until invalidation"
        )

        self.assertEqual(
            len(self.client.get(LIST_URL).data["results"]), 1
        )

    def test_create_invalidates_cache(self) -> None:
        self.client.get(LIST_URL)
        self.client.force_authenticate(self.staff)

        response = self.client.post(
            LIST_URL, {"name": "Theatre"}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(cache.keys("categories_list:*"), [])

        self.client.force_authenticate(None)
        self.assertEqual(
            len(self.client.get(LIST_URL).data["results"]), 2
        )

    def test_update_invalidates_cache(self) -> None:
        self.client.get(LIST_URL)
        self.client.force_authenticate(self.staff)

        response = self.client.patch(
            detail_url(self.category.pk), {"name": "Jazz"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(cache.keys("categories_list:*"), [])

        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.get(LIST_URL).data["results"][0]["name"],
            "Jazz",
        )

    def test_delete_invalidates_cache(self) -> None:
        self.client.get(LIST_URL)
        self.client.force_authenticate(self.staff)

        response = self.client.delete(
            detail_url(self.category.pk)
        )

        self.assertEqual(response.status_code, 204)
        self.assertEqual(cache.keys("categories_list:*"), [])

        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.get(LIST_URL).data["results"], []
        )


class CategoryTranslationTests(BaseCategoryTestCase):
    def test_model_metadata_is_translated(self) -> None:
        expected = {
            "en": ("Category", "Categories", "Name", "Description"),
            "ru": ("Категория", "Категории", "Название", "Описание"),
            "kk": ("Санат", "Санаттар", "Атауы", "Сипаттама"),
        }
        meta = Category._meta

        for language, labels in expected.items():
            with self.subTest(language=language), \
                    translation.override(language):
                self.assertEqual(
                    (
                        str(meta.verbose_name),
                        str(meta.verbose_name_plural),
                        str(meta.get_field("name").verbose_name),
                        str(meta.get_field("description").verbose_name),
                    ),
                    labels,
                )

    def test_app_and_admin_labels_are_translated(self) -> None:
        config = apps.get_app_config("categories")
        description = CategoryAdmin.description_preview.short_description

        with translation.override("ru"):
            self.assertEqual(str(config.verbose_name), "Категории")
            self.assertEqual(str(description), "Описание")

        with translation.override("kk"):
            self.assertEqual(str(config.verbose_name), "Санаттар")
            self.assertEqual(str(description), "Сипаттама")

    def test_api_error_uses_accept_language(self) -> None:
        self.create_event()
        self.client.force_authenticate(self.staff)

        expected = {
            "ru": "Невозможно удалить категорию, так как она связана "
                  "с существующими мероприятиями.",
            "kk": "Санатты жою мүмкін емес, себебі ол бар іс-шаралармен "
                  "байланысты.",
        }

        for language, message in expected.items():
            with self.subTest(language=language):
                response = self.client.delete(
                    detail_url(self.category.pk),
                    HTTP_ACCEPT_LANGUAGE=language,
                )
                self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data["detail"], message)

    def test_admin_changelist_is_translated(self) -> None:
        superuser = create_user("admin@example.com", is_staff=True)
        superuser.is_superuser = True
        superuser.preferred_language = "ru"
        superuser.save()
        self.client.force_login(superuser)

        response = self.client.get("/admin/categories/category/")

        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertContains(response, "Категории")
        self.assertContains(response, "Описание")
