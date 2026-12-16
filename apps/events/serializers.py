from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as ModelValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from .models import Event, EventImage, EventSchedule


def validate_model(instance, attrs, model) -> None:
    candidate = model()

    if instance is not None:
        for field in model._meta.concrete_fields:
            setattr(candidate, field.attname, getattr(instance, field.attname))

    for name, value in attrs.items():
        setattr(candidate, name, value)

    try:
        candidate.clean()
    except ModelValidationError as exc:
        raise serializers.ValidationError(exc.message_dict) from exc


class EventCategorySummarySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class EventVenueSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class EventOrganizerSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ("id", "first_name", "last_name")
        read_only_fields = fields


class EventListSerializer(serializers.ModelSerializer):
    category = EventCategorySummarySerializer(read_only=True)
    venue = EventVenueSummarySerializer(read_only=True)
    organizer = EventOrganizerSummarySerializer(read_only=True)
    registrations_count = serializers.IntegerField(read_only=True)
    free_seats = serializers.IntegerField(read_only=True)

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "organizer",
            "category",
            "venue",
            "starts_at",
            "capacity",
            "status",
            "registrations_count",
            "free_seats",
        )
        read_only_fields = fields


class EventWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "organizer",
            "category",
            "venue",
            "starts_at",
            "capacity",
            "status",
            "description",
        )
        read_only_fields = ("organizer", "status")

    def validate(self, attrs: dict) -> dict:
        validate_model(self.instance, attrs, Event)
        return attrs


class EventChildSerializer(serializers.ModelSerializer):
    def validate_event(self, event: Event) -> Event:
        if event.organizer_id != self.context["request"].user.pk:
            raise serializers.ValidationError(
                _("Only the organizer can modify this event.")
            )

        if self.instance is not None and self.instance.event_id != event.pk:
            raise serializers.ValidationError(
                _("The parent event cannot be changed.")
            )

        return event


class EventImageSerializer(EventChildSerializer):
    class Meta:
        model = EventImage
        fields = ("id", "event", "image", "caption")


class EventScheduleSerializer(EventChildSerializer):
    class Meta:
        model = EventSchedule
        fields = (
            "id",
            "event",
            "title",
            "description",
            "starts_at",
            "ends_at",
        )

    def validate(self, attrs: dict) -> dict:
        validate_model(self.instance, attrs, EventSchedule)
        return attrs


class EventImageReadSerializer(EventImageSerializer):
    class Meta(EventImageSerializer.Meta):
        read_only_fields = EventImageSerializer.Meta.fields


class EventScheduleReadSerializer(EventScheduleSerializer):
    class Meta(EventScheduleSerializer.Meta):
        read_only_fields = EventScheduleSerializer.Meta.fields


class EventDetailSerializer(EventWriteSerializer):
    images = EventImageReadSerializer(many=True, read_only=True)
    schedules = EventScheduleReadSerializer(many=True, read_only=True)

    class Meta(EventWriteSerializer.Meta):
        fields = (
            *EventWriteSerializer.Meta.fields,
            "created_at",
            "updated_at",
            "images",
            "schedules",
        )
