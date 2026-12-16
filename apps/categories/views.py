from rest_framework.decorators import action
from apps.abstracts.mixins import CacheListMixin
from rest_framework.viewsets import ModelViewSet
from rest_framework.serializers import BaseSerializer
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


class CategoryViewSet(CacheListMixin, ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategoryListSerializer
    permission_classes = [IsAdminOrReadOnly]

    CACHE_KEY_PREFIX = "categories_list"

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

        page = self.paginate_queryset(events)
        if page is not None:
            serializer = CategoryEventSerializer(
                page,
                many=True,
                context={"request": request}
            )
            return self.get_paginated_response(serializer.data)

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

    def perform_create(self, serializer: BaseSerializer) -> None:
        super().perform_create(serializer)
        notify_organizers_new_category.delay(serializer.instance.pk)

    @method_decorator(throttle(rate="10/m", key="user"))
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @method_decorator(throttle(rate="10/m", key="user"))
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @method_decorator(throttle(rate="10/m", key="user"))
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    # For protectedError
    # @method_decorator(throttle(rate="10/m", key="user"))
    # def destroy(self, request, *args, **kwargs):

    @action(detail=False, methods=["get"])
    def popular(self, request: Request) -> Response:
        popular_categories = cache.get(
            POPULAR_CATEGORIES_CACHE_KEY, []
        )
        return Response(popular_categories)
