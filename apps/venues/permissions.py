from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.request import Request
from rest_framework.views import APIView


class IsAdminOrReadOnly(BasePermission):
    """
    Allow read access to everyone.
    Only staff users can create, update or delete venues.
    """

    def has_permission(
        self,
        request: Request,
        view: APIView,
    ) -> bool:
        if request.method in SAFE_METHODS:
            return True

        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
        )

    def has_object_permission(self, request, view, obj):
        if not obj.is_active:
            return bool(
                request.user
                and request.user.is_authenticated
                and request.user.is_staff
            )

        if request.method in SAFE_METHODS:
            return True

        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_staff
        )
