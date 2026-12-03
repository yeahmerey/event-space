from rest_framework.routers import SimpleRouter

from apps.registrations.views import RegistrationViewSet, TicketViewSet

router = SimpleRouter()
router.register("tickets", TicketViewSet, basename="tickets")
router.register("", RegistrationViewSet, basename="registrations")

urlpatterns = router.urls
