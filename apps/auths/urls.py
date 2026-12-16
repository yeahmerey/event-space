from rest_framework.routers import DefaultRouter
from django.urls import path

from apps.auths.views import (
    CustomTokenRefreshView,
    OrganizationViewSet,
    UserProfileViewSet,
    UserViewSet,
)

router = DefaultRouter(trailing_slash=False)
router.register("users", UserViewSet, basename="users")
router.register("profiles", UserProfileViewSet, basename="profiles")

router.register(
    "organizations", OrganizationViewSet, basename="organizations"
)

urlpatterns = [
    path(
        "token/refresh",
        CustomTokenRefreshView.as_view(),
        name="token_refresh",
        ),
] + router.urls
