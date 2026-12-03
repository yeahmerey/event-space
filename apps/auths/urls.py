from rest_framework.routers import DefaultRouter

from apps.auths.views import (
    OrganizationViewSet,
    UserProfileViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="users")
router.register("profiles", UserProfileViewSet, basename="profiles")

router.register(
    "organizations", OrganizationViewSet, basename="organizations"
)

urlpatterns = router.urls