from rest_framework.viewsets import ModelViewSet
from django.db.models import Q, QuerySet, ProtectedError, Count
 
from rest_framework.exceptions import ValidationError
from apps.venues.models import Venue
from apps.events.models import Event
from apps.venues.serializers import (
    VenueListSerializer,
    VenueEventSerializer,
    VenueWriteSerializer, 
    VenueDetailSerializer, 
)
from apps.venues.permissions import IsAdminOrReadOnly
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from django.core.cache import cache
from django.utils.decorators import method_decorator
from apps.abstracts.decorators import throttle
from apps.venues.tasks import notify_organizers_venue_deactivated
from django.utils.translation import gettext as _

class VenueViewSet(ModelViewSet):
    """
    A viewset for viewing and editing venue instances.
    """
    serializer_class = VenueListSerializer
    permission_classes = [IsAdminOrReadOnly]
    CACHE_TIMEOUT = 300
    CACHE_KEY_PREFIX = "venues_list"


    def get_serializer_class(self) -> type: 
        """Return serializer based on the action."""
        if self.action == "retrieve" :
            return VenueDetailSerializer

        if self.action in ("create", "update", "partial_update"):
            return VenueWriteSerializer

        return VenueListSerializer

    def get_queryset(self) -> QuerySet[Venue]:
        user = self.request.user

        queryset = Venue.objects.all()

        #Regular users can only see active venues, while staff users can see all venues.
        if not user.is_authenticated or not user.is_staff:
            queryset = queryset.filter(is_active=True)

        #Filter venues by city. 
        city = self.request.query_params.get("city")
        if city:
            queryset = queryset.filter(city__iexact=city)

        #Filter venues by name or address. 
        search = self.request.query_params.get("search")
        if search: 
            queryset = queryset.filter(
                Q(name__icontains=search) | 
                Q(address__icontains=search)
            )

        #Filter venue by minimum capacity. 
        min_capacity = self.request.query_params.get(
            "min_capacity"
        )
        if min_capacity is not None: 
            try: 
                min_capacity = int(min_capacity)
            except ValueError: 
                raise ValidationError(
                    _("Invalid minimum capacity.")
                )

            queryset = queryset.filter(
                capacity__gte=min_capacity
            )
        #Count upcoming published events.
        if self.action in ("list", "retrieve"):
            queryset = queryset.annotate(
                upcoming_events_count=Count(
                    "events", 
                    filter=Q(
                        events__status=Event.Status.PUBLISHED, 
                        events__starts_at__gte=timezone.now(),
                    ),
                )
            )
        return queryset.order_by("id")

    @action(detail=True, methods=["get"])
    def events(self, request, pk=None):
        """
        Retrieve all published events for a specific venue.
        """
        venue = self.get_object()

        events = Event.objects.filter(
            venue=venue, 
            starts_at__gte=timezone.now(),
            status=Event.Status.PUBLISHED
        ).order_by("starts_at")

        serializer = VenueEventSerializer(
            events,
            many=True,
        )

        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"], 
        permission_classes=[IsAdminOrReadOnly],
    )
    def deactivate(self, request, pk=None):
        """
        Deactivate a specific venue. Only staff users can perform this action.
        """
        venue = self.get_object()

        venue.is_active = False
        venue.save(update_fields=["is_active"])
        self.invalidate_venues_cache()  # Invalidate the cache after deactivating a venue
        notify_organizers_venue_deactivated.delay(venue.id)
        return Response(
            {"detail": _("Venue '%(name)s' has been deactivated.") % {"name": venue.name}},
            status=status.HTTP_200_OK,
        )

    def get_cache_key(self): 
        user = self.request.user
        city = self.request.query_params.get("city", "").strip().lower()

        user_type = "staff" if user.is_authenticated and user.is_staff else "public"

        search = self.request.query_params.get("search", "")
        capacity = self.request.query_params.get(
            "min_capacity", ""
        )
        page = self.request.query_params.get("page", "1")
        page_size = self.request.query_params.get(
            "page_size", "10"
        )
        return (
            f"{self.CACHE_KEY_PREFIX}:v2:{user_type}:"
            f"{city or 'all'}:{search}:{capacity}"
            f"{page}:{page_size}"
        )

    def list(self, request, *args, **kwargs):
        cache_key = self.get_cache_key()
        cached_data = cache.get(cache_key)

        if cached_data is not None:
            return Response(cached_data)

        queryset = self.filter_queryset(self.get_queryset())

        page = self.paginate_queryset(queryset)

        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
        else: 
            serializer = self.get_serializer(queryset, many=True)
            response = Response(serializer.data)

        cache.set(
            cache_key,
            response.data,
            self.CACHE_TIMEOUT,
        )
        
        return response

    def invalidate_venues_cache(self):
        cache.delete_pattern(f"{self.CACHE_KEY_PREFIX}:*")

    def perform_create(self, serializer):
        serializer.save()
        self.invalidate_venues_cache()

    def perform_update(self, serializer):
        serializer.save()
        self.invalidate_venues_cache()

    def perform_destroy(self, instance):
        instance.delete()
        self.invalidate_venues_cache()
    
    @method_decorator(throttle(rate="10/m", key="user"))
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)


    @method_decorator(throttle(rate="10/m", key="user"))
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)


    @method_decorator(throttle(rate="10/m", key="user"))
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)


    @method_decorator(throttle(rate="10/m", key="user"))
    def destroy(
        self, request: Request, *args, **kwargs
    ) -> Response:
        """Handle deletion of protected venues."""
        try: 
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {
                    "detail" : _(
                        "Cannot delete venue with existing events."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        

    # @action(
    #     detail=True,
    #     methods=["post"],
    #     permission_classes=[IsAdminOrReadOnly],
    # )
    # @method_decorator(throttle(rate="10/m", key="user"))
    # def deactivate(self, request, pk=None):
        