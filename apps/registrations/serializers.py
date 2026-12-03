from typing import Any

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError

from apps.events.models import Event
from apps.registrations.models import Registration, Ticket


class TicketSerializer(serializers.ModelSerializer):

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
        read_only_fields = ["id", "code", "registration", "created_at"]


class RegistrationTicketSerializer(serializers.ModelSerializer):

    class Meta:
        model = Ticket
        fields = ["id", "code", "status"]
        read_only_fields = fields


class RegistrationSerializer(serializers.ModelSerializer):

    user = serializers.EmailField(source="user.email", read_only=True)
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
        read_only_fields = ["id", "status", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is None:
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


class CheckInSerializer(serializers.Serializer):
    code = serializers.CharField()


class FreeSeatsQuerySerializer(serializers.Serializer):
    event = serializers.PrimaryKeyRelatedField(
        queryset=Event.objects.filter(status=Event.Status.PUBLISHED)
    )
