from rest_framework import serializers

from apps.categories.models import Category
from apps.events.models import Event
from apps.venues.models import Venue

class CategoryListSerializer(serializers.ModelSerializer):
    events_count = serializers.IntegerField(
        read_only=True
    )
    class Meta: 
        model = Category
        fields = [
            "id", 
            "name",
            "slug", 
            "description",
            "events_count", 
        ]
        read_only_fields = ["id", "slug"]

class CategoryDetailSerializer(CategoryListSerializer):
    pass

class CategoryWriteSerializer(serializers.ModelSerializer): 
    class Meta: 
        model = Category
        fields = ["id", "name", "slug", "description"]
        read_only_fields = ["id", "slug"]

class CategoryVenueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Venue
        fields = [
            "id",
            "name",
            "address",
            "capacity",
        ]
        read_only_fields = fields

class CategoryEventSerializer(serializers.ModelSerializer):
    venue = CategoryVenueSerializer(read_only=True)
    class Meta: 
        model = Event
        fields = [
            "id", 
            "title",
            "description", 
            "starts_at", 
            "status", 
            "capacity",
            "venue",
        ]
        read_only_fields = fields

