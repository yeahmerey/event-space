from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.http import JsonResponse
from django.contrib.auth.models import AnonymousUser
from django.test.utils import override_settings

from apps.abstracts.decorators import throttle


@throttle(rate="2/m", key="ip")
def test_throttled_view(request):
    return JsonResponse({"detail": "Request successful."})


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache"
            }
        }
    )
class ThrottleTestCase(TestCase):
    def setUp(self):
        cache.clear()  # Clear the cache before each test
        self.factory = RequestFactory()

    def test_throttle_limit(self):
        responses = []

        for _ in range(3):
            request = self.factory.get(
                "/test-throttle/",
                REMOTE_ADDR="192.0.2.100",
            )
            request.user = AnonymousUser()

            response = test_throttled_view(request)
            responses.append(response.status_code)

        self.assertEqual(responses, [200, 200, 429])
