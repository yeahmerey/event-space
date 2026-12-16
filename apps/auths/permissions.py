from typing import Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request


class IsSelfOrAdmin(BasePermission):
    def has_permission(self, request: Request, view: Any) -> bool:
        return request.user.is_authenticated

    def has_object_permission(
        self, request: Request, view: Any, obj: Any
    ) -> bool:
        return obj == request.user or request.user.is_staff


class IsOrganizationOwnerOrReadOnly(BasePermission):
    def has_permission(self, request: Request, view: Any) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_authenticated

    def has_object_permission(
        self, request: Request, view: Any, obj: Any
    ) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return obj.owner == request.user
