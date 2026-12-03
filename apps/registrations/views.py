from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.status import HTTP_400_BAD_REQUEST
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from django.db import transaction
from django.db.models import Q, QuerySet
from django.shortcuts import get_object_or_404

from apps.registrations.models import Registration, Ticket
from apps.registrations.permissions import (
    IsEventOrganizer,
    IsRegistrationOwnerOrStaff,
)
from apps.registrations.serializers import (
    CheckInSerializer,
    RegistrationSerializer,
    RegistrationStatusSerializer,
    TicketSerializer,
)

ID_REGEX = r"\d+"
ONLY_ACTIVE_ERROR = "Only an active registration can be cancelled."
TICKET_NOT_VALID_ERROR = "This ticket is not valid (already used or void)."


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

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.save(user=self.request.user)

    def perform_destroy(self, instance: Registration) -> None:
        with transaction.atomic():
            Ticket.objects.filter(registration=instance).delete()
            instance.delete()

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

        registration.refresh_from_db()
        return Response(self.get_serializer(registration).data)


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
