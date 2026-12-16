from rest_framework import serializers

from apps.venues.models import Venue
from apps.events.models import Event
from django.utils.translation import gettext_lazy as _


class VenueListSerializer(serializers.ModelSerializer):
    upcoming_events_count = serializers.IntegerField(
        read_only=True
    )

    class Meta:
        model = Venue
        fields = [
            "id",
            "name",
            "address",
            "city",
            "capacity",
            "is_active",
            "created_at",
            "upcoming_events_count",
        ]
        read_only_fields = ["id", "created_at"]


class VenueDetailSerializer(VenueListSerializer):
    pass


class VenueWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Venue
        fields = [
            "id",
            "name",
            "address",
            "city",
            "capacity",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_capacity(self, value: int) -> int:
        if value < 1:
            raise serializers.ValidationError(
                _("Capacity must be at least 1.")
            )
        return value


class VenueEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "starts_at",
            "status",
            "capacity",
        ]
        read_only_fields = fields
