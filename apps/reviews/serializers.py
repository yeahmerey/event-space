from typing import Any
 
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
 
from apps.reviews.models import Review, ReviewReply
 
 
class ReviewReplySerializer(serializers.ModelSerializer):
   author = serializers.EmailField(source="author.email", read_only=True)
 
   class Meta:
       model = ReviewReply
       fields = [
           "id",
           "review",
           "author",
           "content",
           "created_at",
           "updated_at",
       ]
       read_only_fields = ["id", "author", "created_at", "updated_at"]
 
   def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
       if self.instance is None:
           reply = ReviewReply(
               author=self.context["request"].user,
               **attrs,
           )
           try:
               reply.full_clean(exclude=["id"])
           except DjangoValidationError as error:
               raise serializers.ValidationError(error.message_dict)
       return attrs
 
 
class ReviewSerializer(serializers.ModelSerializer):
   user = serializers.EmailField(source="user.email", read_only=True)
   replies = ReviewReplySerializer(many=True, read_only=True)
 
   class Meta:
       model = Review
       fields = [
           "id",
           "user",
           "event",
           "rating",
           "comment",
           "replies",
           "created_at",
           "updated_at",
       ]
       read_only_fields = ["id", "replies", "created_at", "updated_at"]
 
   def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
       if self.instance is None:
           review = Review(
               user=self.context["request"].user,
               **attrs,
           )
           try:
               review.full_clean(exclude=["id"])
           except DjangoValidationError as error:
               raise serializers.ValidationError(error.message_dict)
       return attrs