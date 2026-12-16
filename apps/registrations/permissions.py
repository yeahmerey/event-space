from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from django.utils.translation import gettext_lazy as _

from apps.registrations.models import Registration, Ticket

STAFF_ONLY_ACTIONS = ("update", "partial_update")


class IsRegistrationOwnerOrStaff(BasePermission):
    message = _("Only the owner or staff can manage this registration.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self, request: Request, view: APIView, obj: Registration
    ) -> bool:
        if request.user.is_staff:
            return True

        if getattr(view, "action", None) in STAFF_ONLY_ACTIONS:
            return False

        return obj.user_id == request.user.id


class IsEventOrganizer(BasePermission):
    message = _("Only the event organizer can manage this ticket.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self, request: Request, view: APIView, obj: Ticket
    ) -> bool:
        return obj.registration.event.organizer_id == request.user.id
