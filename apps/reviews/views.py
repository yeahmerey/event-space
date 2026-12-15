from typing import Any

from django.db.models import QuerySet
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.abstracts.decorators import throttle
from apps.reviews.caches import get_average_rating, reset_average_rating
from apps.reviews.models import Review, ReviewReply
from apps.reviews.permissions import (
    IsEventOrganizerForReply,
    IsReviewAuthorOrReadOnly,
)
from apps.reviews.serializers import ReviewReplySerializer, ReviewSerializer
from apps.reviews.tasks import (
    notify_author_new_reply,
    notify_organizer_new_review,
)

REVIEW_RATE = "5/m"


class ReviewViewSet(ModelViewSet):
    serializer_class = ReviewSerializer
    permission_classes = [IsReviewAuthorOrReadOnly]

    def get_queryset(self) -> QuerySet[Review]:
        queryset = Review.objects.select_related("event", "user")
        event_id = self.request.query_params.get("event")
        if event_id:
            queryset = queryset.filter(event_id=event_id)
        return queryset

    @method_decorator(throttle(rate=REVIEW_RATE, key="user"))
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer: ReviewSerializer) -> None:
        review = serializer.save(user=self.request.user)
        reset_average_rating(review.event_id)
        notify_organizer_new_review.delay(review.id)

    def perform_update(self, serializer: ReviewSerializer) -> None:
        review = serializer.save()
        reset_average_rating(review.event_id)

    def perform_destroy(self, instance: Review) -> None:
        event_id = instance.event_id
        instance.delete()
        reset_average_rating(event_id)

    @action(detail=False, methods=["get"])
    def my(self, request: Request) -> Response:
        reviews = self.get_queryset().filter(user=request.user)
        serializer = self.get_serializer(reviews, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def rating(self, request: Request) -> Response:
        event_id = request.query_params.get("event")
        if not event_id:
            return Response(
                {"detail": _("Query parameter 'event' is required.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "event": int(event_id),
                "average_rating": get_average_rating(int(event_id)),
            }
        )


class ReviewReplyViewSet(ModelViewSet):
    serializer_class = ReviewReplySerializer
    permission_classes = [IsEventOrganizerForReply]

    def get_queryset(self) -> QuerySet[ReviewReply]:
        queryset = ReviewReply.objects.select_related(
            "review", "author", "review__event"
        )
        review_id = self.request.query_params.get("review")
        if review_id:
            queryset = queryset.filter(review_id=review_id)
        return queryset

    def perform_create(self, serializer: ReviewReplySerializer) -> None:
        reply = serializer.save(author=self.request.user)
        notify_author_new_reply.delay(reply.id)
