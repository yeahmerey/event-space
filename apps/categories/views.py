from rest_framework.decorators import action
from apps.abstracts.mixins import CacheListMixin
from rest_framework.viewsets import ModelViewSet
from rest_framework.serializers import BaseSerializer
from apps.abstracts.mixins import CacheListMixin
from django.core.cache import cache
from rest_framework import status
from apps.categories.models import Category
from apps.categories.serializers import (
    CategoryListSerializer,
    CategoryDetailSerializer,
    CategoryEventSerializer,
    CategoryWriteSerializer,
    )
from rest_framework.response import Response
from rest_framework.request import Request
from apps.categories.permissions import IsAdminOrReadOnly
from apps.events.models import Event
from django.db.models import ProtectedError
from apps.abstracts.decorators import throttle
from django.utils.decorators import method_decorator
from apps.categories.tasks import notify_organizers_new_category
from django.utils.translation import gettext as _
from apps.categories.constants import (
    POPULAR_CATEGORIES_CACHE_KEY,
)
from django.db.models import QuerySet, Count, Q

class CategoryViewSet(ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategoryListSerializer
    permission_classes = [IsAdminOrReadOnly]

    CACHE_KEY="categories_list"
    CACHE_TIMEOUT=300

    def get_serializer_class(self) -> type[BaseSerializer]:
        """Select serializer based on the current action"""
        if self.action == "retrieve":
            return CategoryDetailSerializer

        if self.action in ("create", "update", "partial_update"):
            return CategoryWriteSerializer

        return CategoryListSerializer

    def get_queryset(self) -> QuerySet[Category]:
        queryset = super().get_queryset()
        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)

        if self.action in ("list", "retrieve"):
            queryset = queryset.annotate(
                events_count=Count(
                    "events",
                    filter=Q(
                        events__status=Event.Status.PUBLISHED
                    ),
                )
            )
        return queryset.order_by("id")

    # Override the list method to return all categories.
    @action(detail=True, methods=["get"])
    def events(
        self,
        request: Request,
        pk: str | None = None,
    ) -> Response:
        category = self.get_object()

        events = category.events.filter(
            status=Event.Status.PUBLISHED
        ).select_related("venue").order_by("starts_at")

        serializer = CategoryEventSerializer(
            events,
            many=True,
            context={"request": request}
        )

        return Response(serializer.data)

    # Override the destroy method to handle ProtectedError when trying to
    # delete a category associated with events.
    def destroy(self, request: Request, *args, **kwargs) -> Response:
        instance = self.get_object()

        try:
            self.perform_destroy(instance)
            cache.delete_pattern(f"{self.CACHE_KEY}*")
        except ProtectedError:
            return Response(
                {
                    "detail": _(
                        "Cannot delete category because it is "
                        "associated with existing events."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    def list(self, request, *args, **kwargs):
        search = request.query_params.get("search", "")
        page = request.query_params.get("page", "1")
        page_size = request.query_params.get("page_size", "10")
        cache_key = (
            f"{self.CACHE_KEY}:v2:{search}"
            f"{page}:{page_size}"
        )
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

    def perform_create(self, serializer):
        serializer.save()
        cache.delete_pattern(f"{self.CACHE_KEY}*")

    def perform_update(self, serializer):
        serializer.save()
        cache.delete_pattern(f"{self.CACHE_KEY}*")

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
        cache.delete_pattern(f"{self.CACHE_KEY}*")
    #For protectedError
    # @method_decorator(throttle(rate="10/m", key="user"))
    # def destroy(self, request, *args, **kwargs):
    @action(detail=False, methods=["get"])
    def popular(self, request: Request):
        popular_categories = cache.get(POPULAR_CATEGORIES_CACHE_KEY)

        return Response(popular_categories)
