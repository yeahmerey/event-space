from django.core.cache import cache
from django.db import transaction
from django.db.models import ProtectedError, Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .caches import public_events_version
from .models import Event
from .permissions import IsOrganizerOrReadOnly
from .serializers import (
    EventDetailSerializer,
    EventImageSerializer,
    EventListSerializer,
    EventScheduleSerializer,
    EventWriteSerializer,
    EventImageReadSerializer,
    EventScheduleReadSerializer,
    validate_model,
)


class EventCreationThrottle(UserRateThrottle):
    scope = "event_creation"
    rate = "5/min"


class EventViewSet(viewsets.ModelViewSet):
    permission_classes = (IsOrganizerOrReadOnly,)

    def get_throttles(self) -> list:
        if self.action == "create":
            return [EventCreationThrottle()]
        return super().get_throttles()

    def get_queryset(self) -> QuerySet[Event]:
        published = Q(status=Event.Status.PUBLISHED)
        queryset = Event.objects.all()
        user = self.request.user

        if self.action == "my":
            return queryset.filter(organizer=user)

        if self.action == "list" or not user.is_authenticated:
            queryset = queryset.filter(published)
        else:
            queryset = queryset.filter(published | Q(organizer=user))

        if self.action == "retrieve":
            return queryset.prefetch_related("images", "schedules")

        if self.action in {"update", "partial_update", "publish", "cancel"}:
            return queryset.select_for_update()

        return queryset

    def get_serializer_class(self):
        if self.action in {"list", "my"}:
            return EventListSerializer
        if self.action == "retrieve":
            return EventDetailSerializer
        return EventWriteSerializer

    def filter_queryset(self, queryset: QuerySet[Event]) -> QuerySet[Event]:
        queryset = super().filter_queryset(queryset)

        if self.action not in {"list", "my"}:
            return queryset

        params = self.request.query_params
        search = params.get("search", "").strip()

        if search:
            queryset = queryset.filter(title__icontains=search)

        fields = {
            "category": serializers.IntegerField(min_value=1, max_value=2**63 - 1),
            "venue": serializers.IntegerField(min_value=1, max_value=2**63 - 1),
            "status": serializers.ChoiceField(choices=Event.Status.choices),
            "starts_after": serializers.DateTimeField(),
            "starts_before": serializers.DateTimeField(),
        }
        lookups = {
            "category": "category_id",
            "venue": "venue_id",
            "status": "status",
            "starts_after": "starts_at__gte",
            "starts_before": "starts_at__lte",
        }

        for name, field in fields.items():
            if name in params:
                try:
                    value = field.run_validation(params[name])
                except serializers.ValidationError as exc:
                    raise serializers.ValidationError({name: exc.detail}) from exc
                queryset = queryset.filter(**{lookups[name]: value})

        return queryset.order_by("-starts_at", "-pk")

    def list(self, request, *args, **kwargs) -> Response:
        if request.query_params or self.paginator is not None:
            return super().list(request, *args, **kwargs)

        key = (
            f"events:public:list:{public_events_version()}:"
            f"{timezone.get_current_timezone_name()}"
        )
        data = cache.get(key)

        if data is None:
            response = super().list(request, *args, **kwargs)
            cache.set(key, list(response.data), timeout=120)
            return response

        return Response(data)

    def perform_create(self, serializer) -> None:
        serializer.save(organizer=self.request.user)

    @transaction.atomic
    def update(self, request, *args, **kwargs) -> Response:
        return super().update(request, *args, **kwargs)

    @action(detail=False, permission_classes=[IsAuthenticated])
    def my(self, request) -> Response:
        return mixins.ListModelMixin.list(self, request)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None) -> Response:
        return self.change_status(Event.Status.DRAFT, Event.Status.PUBLISHED)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None) -> Response:
        return self.change_status(
            Event.Status.PUBLISHED, Event.Status.CANCELLED,
        )

    def change_status(self, required: str, target: str) -> Response:
        with transaction.atomic():
            event = self.get_object()

            if event.status not in (required, target):
                raise serializers.ValidationError({
                    "status": _("This status transition is unavailable."),
                })

            if event.status != target:
                validate_model(event, {"status": target}, Event)
                event.status = target
                event.save(update_fields=["status", "updated_at"])

            serializer = EventDetailSerializer(
                event, context=self.get_serializer_context(),
            )
            return Response(serializer.data)

    def destroy(self, request, *args, **kwargs) -> Response:
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"detail": _("This event has dependent records.")},
                status=status.HTTP_409_CONFLICT,
            )


class EventChildViewSet(viewsets.ModelViewSet):
    permission_classes = (IsOrganizerOrReadOnly,)

    def get_serializer_class(self):
        if self.action in {"list", "retrieve"}:
            return self.read_serializer_class
        return super().get_serializer_class()

    def get_queryset(self) -> QuerySet:
        queryset = self.serializer_class.Meta.model.objects.select_related(
            "event",
        )
        visible = Q(event__status=Event.Status.PUBLISHED)

        if self.request.user.is_authenticated:
            visible |= Q(event__organizer=self.request.user)

        return queryset.filter(visible)

    def filter_queryset(self, queryset: QuerySet) -> QuerySet:
        queryset = super().filter_queryset(queryset)

        if self.action != "list":
            return queryset

        if "event" in self.request.query_params:
            field = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
            try:
                event_id = field.run_validation(self.request.query_params["event"])
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"event": exc.detail}) from exc
            queryset = queryset.filter(event_id=event_id)

        return queryset.order_by("pk")


class EventImageViewSet(EventChildViewSet):
    serializer_class = EventImageSerializer
    read_serializer_class = EventImageReadSerializer
    parser_classes = (MultiPartParser, FormParser)


class EventScheduleViewSet(EventChildViewSet):
    serializer_class = EventScheduleSerializer
    read_serializer_class = EventScheduleReadSerializer