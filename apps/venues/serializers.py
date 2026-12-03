from rest_framework import serializers

from apps.venues.models import Venue
from apps.events.models import Event

class VenueSerializer(serializers.ModelSerializer):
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