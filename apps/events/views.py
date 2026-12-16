from django.core.cache import cache
from django.db import transaction
from django.db.models import ProtectedError, Q, QuerySet
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import get_language, gettext_lazy as _
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.abstracts.decorators import throttle

from .caches import public_events_version
from .models import Event
from .permissions import IsOrganizerOrReadOnly
from .serializers import (
    EventDetailSerializer,
    EventImageSerializer,
    EventListSerializer,
    EventScheduleSerializer,
    EventWriteSerializer,
    validate_model,
)


class EventViewSet(viewsets.ModelViewSet):
    permission_classes = (IsOrganizerOrReadOnly,)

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

        search = self.request.query_params.get("search", "").strip()
        category = self.request.query_params.get("category", "")

        if search:
            queryset = queryset.filter(title__icontains=search)

        if category:
            field = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
            try:
                category_id = field.run_validation(category)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"category": exc.detail})
            queryset = queryset.filter(category_id=category_id)

        return queryset

    def list(self, request, *args, **kwargs) -> Response:
        params = request.query_params
        if params.get("search", "").strip() or params.get("category"):
            return super().list(request, *args, **kwargs)

        key = (
            f"events:public:list:{public_events_version()}:"
            f"{get_language()}:{timezone.get_current_timezone_name()}:"
            f"{params.get('page', 1)}:{params.get('page_size', '')}"
        )
        data = cache.get(key)

        if data is None:
            response = super().list(request, *args, **kwargs)
            if response.status_code == status.HTTP_200_OK:
                cache.set(key, response.data, timeout=120)
            return response

        return Response(data)

    @method_decorator(throttle(rate="5/m", key="user"))
    def create(self, request, *args, **kwargs) -> Response:
        return super().create(request, *args, **kwargs)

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

    def get_queryset(self) -> QuerySet:
        queryset = self.serializer_class.Meta.model.objects.select_related(
            "event",
        )
        published = Q(event__status=Event.Status.PUBLISHED)

        if self.request.user.is_authenticated:
            published |= Q(event__organizer=self.request.user)

        return queryset.filter(published)


class EventImageViewSet(EventChildViewSet):
    serializer_class = EventImageSerializer
    parser_classes = (MultiPartParser, FormParser)


class EventScheduleViewSet(EventChildViewSet):
    serializer_class = EventScheduleSerializer
