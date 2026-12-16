from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone, translation
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_429_TOO_MANY_REQUESTS,
)
from rest_framework.test import APIClient

from apps.auths.models import User
from apps.categories.models import Category
from apps.events.models import Event
from apps.registrations.models import Registration
from apps.reviews.caches import average_rating_key, get_average_rating
from apps.reviews.models import Review, ReviewReply
from apps.reviews.tasks import ask_for_reviews_for_yesterdays_events
from apps.reviews.views import ReviewViewSet
from apps.venues.models import Venue

TEST_CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}


@override_settings(CACHES=TEST_CACHES)
class BaseReviewTestCase(TestCase):
    url = "/api/reviews/v1/"

    def setUp(self) -> None:
        cache.clear()
        for task in ("notify_organizer_new_review", "notify_author_new_reply"):
            patcher = patch(f"apps.reviews.views.{task}.delay")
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
            starts_at=timezone.now() - timedelta(days=1),
            capacity=100,
            status=Event.Status.COMPLETED,
        )
        Registration.objects.create(
            user=self.user,
            event=self.event,
            status=Registration.Status.ATTENDED,
        )

    def client_for(self, user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def rows(self, response: Response) -> list:
        """Return the list of objects with and without pagination."""
        if isinstance(response.data, dict):
            return response.data["results"]
        return response.data

    def create_review(self, rating: int = 5) -> Review:
        return Review.objects.create(
            user=self.user,
            event=self.event,
            rating=rating,
            comment="Great!",
        )

    def completed_event_attended_by_user(self) -> Event:
        event = Event.objects.create(
            title="Event",
            description="D",
            organizer=self.organizer,
            category=self.event.category,
            venue=self.event.venue,
            starts_at=timezone.now() - timedelta(days=1),
            capacity=100,
            status=Event.Status.COMPLETED,
        )
        Registration.objects.create(
            user=self.user,
            event=event,
            status=Registration.Status.ATTENDED,
        )
        return event


class ReviewCRUDTests(BaseReviewTestCase):
    def test_attended_user_can_create_review(self) -> None:
        response = self.client_for(self.user).post(
            self.url,
            {"event": self.event.id, "rating": 5, "comment": "Great!"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)
        self.assertEqual(Review.objects.count(), 1)

    def test_user_who_did_not_attend_cannot_create_review(self) -> None:
        response = self.client_for(self.other_user).post(
            self.url,
            {"event": self.event.id, "rating": 4, "comment": "Nice"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_cannot_review_incomplete_event(self) -> None:
        self.event.status = Event.Status.PUBLISHED
        self.event.save()
        response = self.client_for(self.user).post(
            self.url,
            {"event": self.event.id, "rating": 3, "comment": "Ok"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_anyone_can_list_reviews(self) -> None:
        self.create_review()
        response = APIClient().get(self.url)
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(self.rows(response)), 1)

    def test_only_author_can_update_review(self) -> None:
        review = self.create_review()

        response = self.client_for(self.other_user).patch(
            f"{self.url}{review.id}/",
            {"rating": 1},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

        response = self.client_for(self.user).patch(
            f"{self.url}{review.id}/",
            {"rating": 1},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_200_OK)

    def test_only_author_can_delete_review(self) -> None:
        review = self.create_review()

        response = self.client_for(self.other_user).delete(
            f"{self.url}{review.id}/"
        )
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)

        response = self.client_for(self.user).delete(f"{self.url}{review.id}/")
        self.assertEqual(response.status_code, HTTP_204_NO_CONTENT)

    def test_my_action_returns_only_own_reviews(self) -> None:
        self.create_review()
        response = self.client_for(self.user).get(f"{self.url}my/")
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(len(self.rows(response)), 1)


class ReviewRatingTests(BaseReviewTestCase):
    def test_rating_endpoint_requires_event_param(self) -> None:
        response = APIClient().get(f"{self.url}rating/")
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_rating_endpoint_returns_average(self) -> None:
        self.create_review(rating=4)
        response = APIClient().get(
            f"{self.url}rating/",
            {"event": self.event.id},
        )
        self.assertEqual(response.status_code, HTTP_200_OK)
        self.assertEqual(response.data["average_rating"], 4.0)

    def test_average_rating_is_cached(self) -> None:
        self.create_review(rating=4)
        get_average_rating(self.event.id)
        self.assertIsNotNone(cache.get(average_rating_key(self.event.id)))

    def test_cache_resets_after_new_review(self) -> None:
        get_average_rating(self.event.id)
        self.client_for(self.user).post(
            self.url,
            {"event": self.event.id, "rating": 5, "comment": "Great!"},
            format="json",
        )
        self.assertIsNone(cache.get(average_rating_key(self.event.id)))


class ReviewReplyTests(BaseReviewTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.review = self.create_review()

    def test_organizer_can_reply(self) -> None:
        response = self.client_for(self.organizer).post(
            f"{self.url}replies/",
            {"review": self.review.id, "content": "Thanks!"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_201_CREATED)

    def test_non_organizer_cannot_reply(self) -> None:
        # There is no object yet on create, so has_object_permission is not
        # called. The check is done by ReviewReply.clean(), that is why the
        # status is 400 and not 403.
        response = self.client_for(self.other_user).post(
            f"{self.url}replies/",
            {"review": self.review.id, "content": "Thanks!"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_non_organizer_cannot_update_existing_reply(self) -> None:
        reply = ReviewReply.objects.create(
            review=self.review, author=self.organizer, content="Thanks!"
        )
        response = self.client_for(self.other_user).patch(
            f"{self.url}replies/{reply.id}/",
            {"content": "Hacked"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_403_FORBIDDEN)


class ReviewThrottleTests(BaseReviewTestCase):
    def test_review_creation_is_throttled(self) -> None:
        client = self.client_for(self.user)
        events = [self.event] + [
            self.completed_event_attended_by_user() for _ in range(4)
        ]

        for event in events:
            client.post(
                self.url,
                {"event": event.id, "rating": 5, "comment": "Great!"},
                format="json",
            )

        extra_event = self.completed_event_attended_by_user()
        response = client.post(
            self.url,
            {"event": extra_event.id, "rating": 5, "comment": "Great!"},
            format="json",
        )
        self.assertEqual(response.status_code, HTTP_429_TOO_MANY_REQUESTS)


class ReviewTaskTests(BaseReviewTestCase):
    def test_review_creation_queues_organizer_notification(self) -> None:
        client = self.client_for(self.user)
        response = client.post(
            self.url,
            {"event": self.event.id, "rating": 5, "comment": "Great!"},
            format="json",
        )
        self.notify_organizer_new_review_delay.assert_called_once_with(
            response.data["id"]
        )

    def test_reply_creation_queues_author_notification(self) -> None:
        review = self.create_review()
        client = self.client_for(self.organizer)
        response = client.post(
            f"{self.url}replies/",
            {"review": review.id, "content": "Thanks!"},
            format="json",
        )
        self.notify_author_new_reply_delay.assert_called_once_with(
            response.data["id"]
        )


class ReviewTranslationTests(BaseReviewTestCase):
    def test_validation_error_is_translated(self) -> None:
        self.event.status = Event.Status.PUBLISHED
        self.event.save()
        review = Review(
            user=self.user,
            event=self.event,
            rating=5,
            comment="Great!",
        )

        with translation.override("ru"):
            with self.assertRaises(ValidationError) as error:
                review.full_clean()
            self.assertIn("Нельзя", str(error.exception))

    def test_model_names_are_translated(self) -> None:
        for language, expected in (("ru", "отзыв"), ("kk", "пікір")):
            with self.subTest(language=language):
                with translation.override(language):
                    self.assertEqual(str(Review._meta.verbose_name), expected)


class ReviewFilterTests(BaseReviewTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.review = self.create_review(rating=4)

    def test_filters_return_matching_reviews(self) -> None:
        for params, expected in (
            ({"rating": 4}, 1),
            ({"rating": 1}, 0),
            ({"user": self.user.id}, 1),
            ({"user": self.other_user.id}, 0),
            ({"event": self.event.id}, 1),
        ):
            with self.subTest(params=params):
                response = APIClient().get(self.url, params)
                self.assertEqual(response.status_code, HTTP_200_OK)
                self.assertEqual(len(self.rows(response)), expected)

    def test_wrong_filter_value_returns_400(self) -> None:
        client = self.client_for(self.organizer)
        for path in (
            "?event=abc",
            "?user=abc",
            "?rating=abc",
            "?event=99999999999999999999",
            "rating/?event=abc",
            "replies/?review=abc",
        ):
            with self.subTest(path=path):
                response = client.get(f"{self.url}{path}")
                self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)

    def test_event_of_review_cannot_be_changed(self) -> None:
        other_event = self.completed_event_attended_by_user()
        self.client_for(self.user).patch(
            f"{self.url}{self.review.id}/",
            {"event": other_event.id, "rating": 2},
            format="json",
        )
        self.review.refresh_from_db()
        self.assertEqual(self.review.rating, 2)
        self.assertEqual(self.review.event_id, self.event.id)


class ReviewOptimizationTests(BaseReviewTestCase):
    def add_review_with_reply(self) -> None:
        review = Review.objects.create(
            user=self.user,
            event=self.completed_event_attended_by_user(),
            rating=5,
            comment="Great!",
        )
        ReviewReply.objects.create(
            review=review, author=self.organizer, content="Thanks!"
        )

    def count_list_queries(self) -> int:
        with CaptureQueriesContext(connection) as queries:
            response = APIClient().get(self.url)
        self.assertEqual(response.status_code, HTTP_200_OK)
        return len(queries)

    def test_number_of_queries_does_not_grow(self) -> None:
        self.add_review_with_reply()
        queries_for_one_review = self.count_list_queries()
        for _ in range(4):
            self.add_review_with_reply()
        self.assertEqual(self.count_list_queries(), queries_for_one_review)

    def test_list_contains_nested_objects(self) -> None:
        self.add_review_with_reply()
        review = self.rows(APIClient().get(self.url))[0]
        self.assertEqual(review["user"]["email"], self.user.email)
        self.assertEqual(review["event"]["title"], "Event")
        self.assertEqual(review["replies_count"], 1)
        self.assertEqual(
            review["replies"][0]["author"]["email"], self.organizer.email
        )

    def test_reminder_is_sent_only_without_review(self) -> None:
        ask_for_reviews_for_yesterdays_events()
        self.assertEqual(len(mail.outbox), 1)

        mail.outbox.clear()
        self.create_review()
        ask_for_reviews_for_yesterdays_events()
        self.assertEqual(len(mail.outbox), 0)


class OneReviewPerPage(PageNumberPagination):
    page_size = 1


class ReviewPaginationTests(BaseReviewTestCase):
    def test_list_and_my_are_paginated(self) -> None:
        self.create_review()
        Review.objects.create(
            user=self.user,
            event=self.completed_event_attended_by_user(),
            rating=4,
            comment="Good",
        )
        client = self.client_for(self.user)

        with patch.object(
            ReviewViewSet, "pagination_class", OneReviewPerPage
        ):
            for url in (self.url, f"{self.url}my/"):
                with self.subTest(url=url):
                    response = client.get(url, {"page": 2})
                    self.assertEqual(response.status_code, HTTP_200_OK)
                    self.assertEqual(response.data["count"], 2)
                    self.assertEqual(len(response.data["results"]), 1)

    def test_my_requires_login(self) -> None:
        response = APIClient().get(f"{self.url}my/")
        self.assertEqual(response.status_code, HTTP_401_UNAUTHORIZED)


class SeedReviewsTests(BaseReviewTestCase):
    def test_command_creates_data_without_duplicates(self) -> None:
        self.completed_event_attended_by_user()

        call_command("seed_reviews", stdout=StringIO())
        self.assertEqual(Review.objects.count(), 2)
        self.assertEqual(ReviewReply.objects.count(), 1)

        call_command("seed_reviews", stdout=StringIO())
        self.assertEqual(Review.objects.count(), 2)
        self.assertEqual(ReviewReply.objects.count(), 1)

    def test_count_limits_number_of_reviews(self) -> None:
        self.completed_event_attended_by_user()
        call_command("seed_reviews", count=1, stdout=StringIO())
        self.assertEqual(Review.objects.count(), 1)
