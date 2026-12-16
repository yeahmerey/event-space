from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Model
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.auths.models import User
from apps.events.models import Event
from apps.reviews.models import Review, ReviewReply


def validate_model(instance: Model) -> None:
    """Run the model checks and turn their errors into a 400 response."""
    try:
        instance.full_clean(exclude=["id"])
    except DjangoValidationError as error:
        raise serializers.ValidationError(error.message_dict) from error


class ReviewUserSerializer(serializers.ModelSerializer):
    """Nested user: the author of a review or of a reply."""

    class Meta:
        model = User
        fields = ("id", "email", "first_name", "last_name")
        read_only_fields = fields


class ReviewEventSerializer(serializers.ModelSerializer):
    """Nested event: only the fields needed next to a review."""

    class Meta:
        model = Event
        fields = ("id", "title", "starts_at")
        read_only_fields = fields


class ReviewReplyListSerializer(serializers.ModelSerializer):
    """GET: how a reply is shown."""

    author = ReviewUserSerializer(read_only=True)

    class Meta:
        model = ReviewReply
        fields = (
            "id",
            "review",
            "author",
            "content",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ReviewReplyWriteSerializer(serializers.ModelSerializer):
    """POST, PUT, PATCH: what the organizer can send."""

    class Meta:
        model = ReviewReply
        fields = ("id", "review", "content")

    def validate_review(self, review: Review) -> Review:
        if self.instance and self.instance.review_id != review.pk:
            raise serializers.ValidationError(
                _("The review of a reply cannot be changed.")
            )
        return review

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is None:
            author = self.context["request"].user
            validate_model(ReviewReply(author=author, **attrs))
        return attrs


class ReviewListSerializer(serializers.ModelSerializer):
    """GET: how a review is shown."""

    user = ReviewUserSerializer(read_only=True)
    event = ReviewEventSerializer(read_only=True)
    replies = ReviewReplyListSerializer(many=True, read_only=True)
    replies_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Review
        fields = (
            "id",
            "user",
            "event",
            "rating",
            "comment",
            "replies_count",
            "replies",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ReviewCreateSerializer(serializers.ModelSerializer):
    """POST: the user chooses an event, a rating and a comment."""

    class Meta:
        model = Review
        fields = ("id", "event", "rating", "comment")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = self.context["request"].user
        validate_model(Review(user=user, **attrs))
        return attrs


class ReviewUpdateSerializer(serializers.ModelSerializer):
    """PUT, PATCH: the event of a review cannot be changed."""

    class Meta:
        model = Review
        fields = ("id", "rating", "comment")
