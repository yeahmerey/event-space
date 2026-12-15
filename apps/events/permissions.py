from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Event


class IsOrganizerOrReadOnly(BasePermission):
    def has_permission(self, request, view) -> bool:
        return request.method in SAFE_METHODS or request.user.is_authenticated

    def has_object_permission(self, request, view, obj) -> bool:
        event = obj if isinstance(obj, Event) else obj.event
        return (
            request.method in SAFE_METHODS
            or event.organizer_id == request.user.pk
        )
