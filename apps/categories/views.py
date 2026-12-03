from rest_framework.decorators import action
from rest_framework.viewsets import ModelViewSet
from django.core.cache import cache
from rest_framework import status
from apps.categories.models import Category
from apps.categories.serializers import CategorySerializer, CategoryEventSerializer
from rest_framework.response import Response
from apps.categories.permissions import IsAdminOrReadOnly
from apps.events.models import Event
from django.db.models import ProtectedError
from rest_framework import status
from apps.abstracts.decorators import throttle
from django.utils.decorators import method_decorator
from apps.categories.tasks import notify_organizers_new_category
from django.utils.translation import gettext as _

class CategoryViewSet(ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]

    CACHE_KEY="categories_list"
    CACHE_TIMEOUT=300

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
            cache.delete(self.CACHE_KEY)
        except ProtectedError:
            return Response(
                {
                    "detail": _("Cannot delete category because it is associated with existing events.")
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    def list(self, request, *args, **kwargs):
        cached_data = cache.get(self.CACHE_KEY)

        if cached_data is not None:
            return Response(cached_data)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)

        cache.set(
            self.CACHE_KEY, 
            serializer.data, 
            self.CACHE_TIMEOUT
        )

        return Response(serializer.data)

    def perform_create(self, serializer):
        serializer.save()
        cache.delete(self.CACHE_KEY)

    def perform_update(self, serializer):
        serializer.save()
        cache.delete(self.CACHE_KEY)

    @method_decorator(throttle(rate="10/m", key="user"))
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @method_decorator(throttle(rate="10/m", key="user"))
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @method_decorator(throttle(rate="10/m", key="user"))
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    def perform_create(self, serializer):
        category = serializer.save()
        notify_organizers_new_category.delay(category.id)
        cache.delete(self.CACHE_KEY)
    #For protectedError
    # @method_decorator(throttle(rate="10/m", key="user"))
    # def destroy(self, request, *args, **kwargs):
    @action(detail=False, methods=["get"])
    def popular(self, request):
        popular_categories = cache.get("popular_categories", [])

        return Response(popular_categories)
