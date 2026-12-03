from typing import Any
 
from django.db.models import Avg, QuerySet
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.reviews.models import Review, ReviewReply
from apps.reviews.permissions import IsEventOrganizerForReply, IsReviewAuthorOrReadOnly
from apps.reviews.serializers import ReviewReplySerializer, ReviewSerializer

class ReviewViewSet(ModelViewSet):
   serializer_class = ReviewSerializer
   permission_classes = [IsReviewAuthorOrReadOnly]
 
   def get_queryset(self) -> QuerySet[Review]:
       queryset = Review.objects.select_related("event", "user")
       event_id = self.request.query_params.get("event")
       if event_id:
           queryset = queryset.filter(event_id=event_id)
       return queryset
 
   def perform_create(self, serializer: ReviewSerializer) -> None:
       serializer.save(user=self.request.user)
 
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
               {"detail": "Query parameter 'event' is required."},
               status=status.HTTP_400_BAD_REQUEST,
           )
       result = Review.objects.filter(event_id=event_id).aggregate(
           average_rating=Avg("rating")
       )
       return Response(result)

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
       serializer.save(author=self.request.user)