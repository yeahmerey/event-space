from typing import Any

from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.permissions import (
    AllowAny,
    BasePermission,
    IsAuthenticated,
)
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.status import HTTP_400_BAD_REQUEST
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from django.db import transaction
from django.db.models import Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _

from apps.abstracts.decorators import throttle
from apps.registrations.caches import get_free_seats, reset_free_seats
from apps.registrations.models import Registration, Ticket
from apps.registrations.permissions import (
    IsEventOrganizer,
    IsRegistrationOwnerOrStaff,
)
from apps.registrations.serializers import (
    CheckInSerializer,
    FreeSeatsQuerySerializer,
    RegistrationSerializer,
    RegistrationStatusSerializer,
    TicketSerializer,
)
from apps.registrations.tasks import send_cancellation_email, send_ticket_email

ID_REGEX = r"\d+"
ONLY_ACTIVE_ERROR = _("Only an active registration can be cancelled.")
TICKET_NOT_VALID_ERROR = _("This ticket is not valid (already used or void).")
REGISTRATION_RATE = "5/m"
CHECK_IN_RATE = "30/m"


class RegistrationViewSet(ModelViewSet):

    permission_classes = [IsRegistrationOwnerOrStaff]
    lookup_value_regex = ID_REGEX

    def get_queryset(self) -> QuerySet[Registration]:
        queryset = Registration.objects.select_related("user", "event", "ticket")
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action in ("update", "partial_update"):
            return RegistrationStatusSerializer
        return RegistrationSerializer

    @method_decorator(throttle(rate=REGISTRATION_RATE, key="user"))
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer: BaseSerializer) -> None:
        registration = serializer.save(user=self.request.user)
        reset_free_seats(registration.event_id)
        send_ticket_email.delay(registration.id)

    def perform_update(self, serializer: BaseSerializer) -> None:
        registration = serializer.save()
        reset_free_seats(registration.event_id)

    def perform_destroy(self, instance: Registration) -> None:
        with transaction.atomic():
            Ticket.objects.filter(registration=instance).delete()
            instance.delete()
        reset_free_seats(instance.event_id)

    @action(detail=False, methods=["get"])
    def my(self, request: Request) -> Response:
        registrations = self.get_queryset().filter(user=request.user)
        serializer = self.get_serializer(registrations, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        registration = self.get_object()
        if registration.status != Registration.Status.ACTIVE:
            return Response({"detail": ONLY_ACTIVE_ERROR}, status=HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            registration.status = Registration.Status.CANCELLED
            registration.save(update_fields=["status"])
            Ticket.objects.filter(registration=registration).update(
                status=Ticket.Status.VOID
            )

        reset_free_seats(registration.event_id)
        send_cancellation_email.delay(registration.id)

        registration.refresh_from_db()
        return Response(self.get_serializer(registration).data)

    @action(
        detail=False,
        methods=["get"],
        url_path="free-seats",
        permission_classes=[AllowAny],
    )
    def free_seats(self, request: Request) -> Response:
        serializer = FreeSeatsQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        event = serializer.validated_data["event"]
        return Response(
            {
                "event": event.id,
                "capacity": event.capacity,
                "free_seats": get_free_seats(event),
            }
        )


class TicketViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    GenericViewSet,
):

    def get_queryset(self) -> QuerySet[Ticket]:
        queryset = Ticket.objects.select_related(
            "registration__user",
            "registration__event",
        )
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(
            Q(registration__user=user) | Q(registration__event__organizer=user)
        )

    def get_permissions(self) -> list[BasePermission]:
        if self.action in ("update", "partial_update", "check_in"):
            return [IsEventOrganizer()]
        return [IsAuthenticated()]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action == "check_in":
            return CheckInSerializer
        return TicketSerializer

    @action(detail=False, methods=["post"], url_path="check-in")
    @method_decorator(throttle(rate=CHECK_IN_RATE, key="user_or_ip"))
    def check_in(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ticket = get_object_or_404(
            Ticket.objects.select_related("registration__event"),
            code=serializer.validated_data["code"],
        )
        self.check_object_permissions(request, ticket)

        if ticket.status != Ticket.Status.VALID:
            return Response(
                {"detail": TICKET_NOT_VALID_ERROR},
                status=HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            ticket.status = Ticket.Status.USED
            ticket.save(update_fields=["status"])
            registration = ticket.registration
            registration.status = Registration.Status.ATTENDED
            registration.save(update_fields=["status"])

        return Response(TicketSerializer(ticket).data)
