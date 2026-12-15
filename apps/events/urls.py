from rest_framework.routers import SimpleRouter

from .views import EventImageViewSet, EventScheduleViewSet, EventViewSet

app_name = "events-api"

router = SimpleRouter()
router.register("events", EventViewSet, basename="event")
router.register("event-images", EventImageViewSet, basename="event-image")
router.register(
    "event-schedules",
    EventScheduleViewSet,
    basename="event-schedule",
)

urlpatterns = router.urls
