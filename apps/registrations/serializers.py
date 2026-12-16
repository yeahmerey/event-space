from typing import Any

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError

from apps.events.models import Event
from apps.registrations.models import Registration, Ticket


class TicketSerializer(serializers.ModelSerializer):
    """GET tickets: list and detail."""

    event = serializers.CharField(
        source="registration.event.title", read_only=True
    )
    user = serializers.EmailField(
        source="registration.user.email", read_only=True
    )

    class Meta:
        model = Ticket
        fields = [
            "id",
            "code",
            "status",
            "registration",
            "event",
            "user",
            "created_at",
        ]
        read_only_fields = fields


class TicketStatusSerializer(serializers.ModelSerializer):
    """PATCH/PUT tickets: the organizer can change only the status."""

    class Meta:
        model = Ticket
        fields = ["id", "status"]
        read_only_fields = ["id"]


class RegistrationTicketSerializer(serializers.ModelSerializer):

    class Meta:
        model = Ticket
        fields = ["id", "code", "status"]
        read_only_fields = fields


class RegistrationEventSerializer(serializers.ModelSerializer):
    """Short event inside a registration."""

    venue = serializers.CharField(source="venue.name", read_only=True)

    class Meta:
        model = Event
        fields = ["id", "title", "starts_at", "venue"]
        read_only_fields = fields


class RegistrationListSerializer(serializers.ModelSerializer):
    """GET registrations: short data for lists."""

    event = RegistrationEventSerializer(read_only=True)

    class Meta:
        model = Registration
        fields = ["id", "event", "status", "created_at"]
        read_only_fields = fields


class RegistrationDetailSerializer(serializers.ModelSerializer):
    """GET one registration: full data with the ticket."""

    user = serializers.EmailField(source="user.email", read_only=True)
    event = RegistrationEventSerializer(read_only=True)
    ticket = RegistrationTicketSerializer(read_only=True)

    class Meta:
        model = Registration
        fields = [
            "id",
            "user",
            "event",
            "status",
            "ticket",
            "created_at",
        ]
        read_only_fields = fields


class RegistrationCreateSerializer(serializers.ModelSerializer):
    """POST registrations: the user sends only the event."""

    class Meta:
        model = Registration
        fields = ["event"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        registration = Registration(
            user=self.context["request"].user,
            **attrs,
        )
        try:
            registration.full_clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict)
        return attrs


class RegistrationStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Registration
        fields = ["id", "status"]
        read_only_fields = ["id"]


class RegistrationFilterSerializer(serializers.Serializer):
    """Query params for GET registrations: ?status= and ?event=."""

    status = serializers.ChoiceField(
        choices=Registration.Status.choices, required=False
    )
    event = serializers.IntegerField(min_value=1, required=False)


class TicketFilterSerializer(serializers.Serializer):
    """Query params for GET tickets: ?status= and ?event=."""

    status = serializers.ChoiceField(
        choices=Ticket.Status.choices, required=False
    )
    event = serializers.IntegerField(min_value=1, required=False)


class CheckInSerializer(serializers.Serializer):
    code = serializers.CharField()


class FreeSeatsQuerySerializer(serializers.Serializer):
    event = serializers.IntegerField(min_value=1)
