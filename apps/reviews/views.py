from typing import Any

from django.db.models import Count, QuerySet
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.viewsets import ModelViewSet

from apps.abstracts.decorators import throttle
from apps.reviews.caches import get_average_rating, reset_average_rating
from apps.reviews.filters import get_number_param
from apps.reviews.models import Review, ReviewReply
from apps.reviews.permissions import (
    IsEventOrganizerForReply,
    IsReviewAuthorOrReadOnly,
)
from apps.reviews.serializers import (
    ReviewCreateSerializer,
    ReviewListSerializer,
    ReviewReplyListSerializer,
    ReviewReplyWriteSerializer,
    ReviewUpdateSerializer,
)
from apps.reviews.tasks import (
    notify_author_new_reply,
    notify_organizer_new_review,
)

REVIEW_RATE = "5/m"


class ReviewViewSet(ModelViewSet):
    permission_classes = [IsReviewAuthorOrReadOnly]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action == "create":
            return ReviewCreateSerializer
        if self.action in ("update", "partial_update"):
            return ReviewUpdateSerializer
        return ReviewListSerializer

    def get_queryset(self) -> QuerySet[Review]:
        queryset = (
            Review.objects.select_related("event", "user")
            .prefetch_related("replies__author")
            .annotate(replies_count=Count("replies"))
            .order_by("-created_at", "-id")
        )

        event_id = get_number_param(self.request, "event")
        if event_id is not None:
            queryset = queryset.filter(event_id=event_id)

        user_id = get_number_param(self.request, "user")
        if user_id is not None:
            queryset = queryset.filter(user_id=user_id)

        rating = get_number_param(self.request, "rating")
        if rating is not None:
            queryset = queryset.filter(rating=rating)

        return queryset

    @method_decorator(throttle(rate=REVIEW_RATE, key="user"))
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer: BaseSerializer) -> None:
        review = serializer.save(user=self.request.user)
        reset_average_rating(review.event_id)
        notify_organizer_new_review.delay(review.id)

    def perform_update(self, serializer: BaseSerializer) -> None:
        review = serializer.save()
        reset_average_rating(review.event_id)

    def perform_destroy(self, instance: Review) -> None:
        event_id = instance.event_id
        instance.delete()
        reset_average_rating(event_id)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated],
    )
    def my(self, request: Request) -> Response:
        reviews = self.get_queryset().filter(user=request.user)

        page = self.paginate_queryset(reviews)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(reviews, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def rating(self, request: Request) -> Response:
        event_id = get_number_param(request, "event")
        if event_id is None:
            return Response(
                {"detail": _("Query parameter 'event' is required.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "event": event_id,
                "average_rating": get_average_rating(event_id),
            }
        )


class ReviewReplyViewSet(ModelViewSet):
    permission_classes = [IsEventOrganizerForReply]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action in ("create", "update", "partial_update"):
            return ReviewReplyWriteSerializer
        return ReviewReplyListSerializer

    def get_queryset(self) -> QuerySet[ReviewReply]:
        queryset = ReviewReply.objects.select_related(
            "review__event", "author"
        )

        review_id = get_number_param(self.request, "review")
        if review_id is not None:
            queryset = queryset.filter(review_id=review_id)

        return queryset

    def perform_create(self, serializer: BaseSerializer) -> None:
        reply = serializer.save(author=self.request.user)
        notify_author_new_reply.delay(reply.id)
