from rest_framework.decorators import action
from rest_framework.viewsets import ModelViewSet

from apps.categories.models import Category
from apps.categories.serializers import CategorySerializer, CategoryEventSerializer
from rest_framework.response import Response
from apps.categories.permissions import IsAdminOrReadOnly
from apps.events.models import Event
from django.db.models import ProtectedError
from rest_framework import status

class CategoryViewSet(ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]

    # Override the list method to return all categories.
    @action(detail=True, methods=["get"])
    def events(self, request, pk=None):
        category = self.get_object()

        events = category.events.filter(
            status=Event.Status.PUBLISHED
        )

        serializer = CategoryEventSerializer(
            events,
            many=True, 
            context={"request": request}
        )
        
        return Response(serializer.data)
    # Override the destroy method to handle ProtectedError when trying to delete a category associated with events.
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        try: 
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {
                    "detail": "Cannot delete category because it is associated with existing events."
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        return Response(status=status.HTTP_204_NO_CONTENT)