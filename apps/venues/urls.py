from rest_framework.routers import DefaultRouter

from apps.venues.views import VenueViewSet

router = DefaultRouter()
router.register(
    "",
    VenueViewSet,
    basename="venues"
)

urlpatterns = router.urls
