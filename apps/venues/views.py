from rest_framework.viewsets import ModelViewSet

from apps.venues.models import Venue
from apps.events.models import Event
from apps.venues.serializers import VenueSerializer , VenueEventSerializer
from apps.venues.permissions import IsAdminOrReadOnly
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone


class VenueViewSet(ModelViewSet):
    """
    A viewset for viewing and editing venue instances.
    """
    serializer_class = VenueSerializer
    permission_classes = [IsAdminOrReadOnly]

    def get_queryset(self):
        user = self.request.user

        queryset = Venue.objects.all()

        #Regular users can only see active venues, while staff users can see all venues.
        if not user.is_authenticated or not user.is_staff:
            queryset = queryset.filter(is_active=True)

        #Filter venues by city. 
        city = self.request.query_params.get("city")
        if city:
            queryset = queryset.filter(city__iexact=city)

        return queryset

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

        return Response(
            {"detail": f"Venue '{venue.name}' has been deactivated."},
            status=status.HTTP_200_OK,
        )
    
        