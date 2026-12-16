from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase
from apps.auths.constants import ACCESS_TOKEN_HEADER, REFRESH_TOKEN_HEADER
from rest_framework_simplejwt.tokens import RefreshToken
from datetime import timedelta

from django.utils import timezone

from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue

from apps.auths.models import Organization, User

USERS_URL = "/api/auths/v1/users"
PASSWORD = "Str0ng-pass-123"


class AuthsTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.user = User.objects.create_user(
            email="user@example.com",
            first_name="Test",
            last_name="User",
            password=PASSWORD,
        )

    @patch("apps.auths.views.send_welcome_email.delay")
    def test_register(self, delay) -> None:
        response = self.client.post(
            f"{USERS_URL}/register",
            {
                "email": "new@example.com",
                "first_name": "New",
                "last_name": "User",
                "password": PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password", response.data)
        delay.assert_called_once()

    def test_login(self) -> None:
        response = self.client.post(
            f"{USERS_URL}/login",
            {"email": self.user.email, "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)
        self.assertIn(REFRESH_TOKEN_HEADER, response.headers)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertEqual(response.data["email"], self.user.email)

    def test_login_is_throttled(self) -> None:
        for _ in range(6):
            response = self.client.post(f"{USERS_URL}/login", {})
        self.assertEqual(response.status_code, 429)

    def test_user_cannot_list_users(self) -> None:
        self.client.force_authenticate(self.user)
        response = self.client.get(USERS_URL)
        self.assertEqual(response.status_code, 403)

    def test_only_owner_can_change_organization(self) -> None:
        organization = Organization.objects.create(
            name="Org",
            description="Test",
            owner=self.user,
            contact_email="org@example.com",
            website="https://example.com",
        )
        stranger = User.objects.create_user(
            email="other@example.com",
            first_name="Other",
            last_name="User",
            password=PASSWORD,
        )
        self.client.force_authenticate(stranger)
        response = self.client.patch(
            f"/api/auths/v1/organizations/{organization.pk}",
            {"name": "Hack"},
        )
        self.assertEqual(response.status_code, 403)

    @patch("apps.auths.views.send_password_reset_email.delay")
    def test_password_reset(self, delay) -> None:
        self.client.post(
            f"{USERS_URL}/password-reset", {"email": self.user.email}
        )
        code = delay.call_args[0][1]
        response = self.client.post(
            f"{USERS_URL}/password-reset/confirm",
            {
                "email": self.user.email,
                "code": code,
                "new_password": "N3w-strong-pass",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("N3w-strong-pass"))

    def test_token_refresh(self) -> None:
        refresh = RefreshToken.for_user(self.user)

        response = self.client.post(
            "/api/auths/v1/token/refresh",
            {"refresh": str(refresh)},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_TOKEN_HEADER, response.headers)
        self.assertNotIn("access", response.data)

    def test_organization_nested_owner(self) -> None:
        organization = Organization.objects.create(
            name="Test Organization",
            description="Test description",
            owner=self.user,
            contact_email="org@example.com",
            website="https://example.com",
        )

        response = self.client.get(
            f"/api/auths/v1/organizations/{organization.pk}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["owner"]["id"],
            self.user.pk,
        )
        self.assertEqual(
            response.data["owner"]["first_name"],
            self.user.first_name,
        )
        self.assertNotIn("email", response.data["owner"])


    def test_profile_read_and_write(self) -> None:
        self.client.force_authenticate(self.user)

        response = self.client.post(
            "/api/auths/v1/profiles",
            {
                "bio": "My profile",
                "phone": "+77001234567",
                "avatar_url": "https://example.com/avatar.png",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        profile_id = response.data["id"]

        profile_url = f"/api/auths/v1/profiles/{profile_id}"

        response = self.client.get(profile_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["id"], self.user.pk)

        response = self.client.patch(
            profile_url,
            {"bio": "Updated profile"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["bio"], "Updated profile")


    def test_user_filters(self) -> None:
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])

        inactive = User.objects.create_user(
            email="inactive@example.com",
            first_name="Inactive",
            last_name="User",
            password=PASSWORD,
            is_active=False,
        )

        self.client.force_authenticate(self.user)

        response = self.client.get(
            USERS_URL,
            {"search": "inactive", "is_active": "false"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"], inactive.pk
        )


    def test_organization_filters(self) -> None:
        organization = Organization.objects.create(
            name="Tech Events",
            description="Test description",
            owner=self.user,
            contact_email="org@example.com",
            website="https://example.com",
        )

        response = self.client.get(
            "/api/auths/v1/organizations",
            {"search": "tech", "owner": self.user.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"], organization.pk
        )


    def test_user_events_count(self) -> None:
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])

        category = Category.objects.create(name="Technology")

        venue = Venue.objects.create(
            name="Conference Hall",
            address="Abay 1",
            city="Almaty",
            capacity=100,
        )

        Event.objects.create(
            title="Tech Conference",
            description="Test event",
            organizer=self.user,
            category=category,
            venue=venue,
            starts_at=timezone.now() + timedelta(days=3),
            capacity=50,
            status=Event.Status.DRAFT,
        )

        self.client.force_authenticate(self.user)

        response = self.client.get(USERS_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["results"][0]["events_count"], 1
        )