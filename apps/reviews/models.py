from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Review(models.Model):
    """A rating and a comment left by a user who attended an event."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews",
        verbose_name=_("user"),
    )
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="reviews",
        verbose_name=_("event"),
    )
    rating = models.PositiveSmallIntegerField(
        _("rating"),
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(_("comment"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("review")
        verbose_name_plural = _("reviews")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "event"],
                name="unique_review_user_event",
            )
        ]

    def clean(self) -> None:
        super().clean()

        if not self.user_id or not self.event_id:
            return

        from apps.events.models import Event
        from apps.registrations.models import Registration

        errors = {}

        if self.event.status != Event.Status.COMPLETED:
            errors["event"] = _(
                "Not possible to comment on an incomplete event."
            )

        attended = Registration.objects.filter(
            user_id=self.user_id,
            event_id=self.event_id,
            status=Registration.Status.ATTENDED,
        ).exists()

        if not attended:
            errors["user"] = _(
                "Only users who attended the event can leave a review."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.event.title} - {self.user.email}: {self.rating}/5"


class ReviewReply(models.Model):
    """An answer of the event organizer to a review."""

    review = models.ForeignKey(
        Review,
        on_delete=models.CASCADE,
        related_name="replies",
        verbose_name=_("review"),
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="review_replies",
        verbose_name=_("author"),
    )
    content = models.TextField(_("content"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("review reply")
        verbose_name_plural = _("review replies")
        ordering = ["created_at"]

    def clean(self) -> None:
        super().clean()

        if not self.review_id or not self.author_id:
            return

        if self.author_id != self.review.event.organizer_id:
            raise ValidationError(
                {"author": _("Only the event organizer can reply to reviews.")}
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"Reply by {self.author.email} to review #{self.review_id}"
