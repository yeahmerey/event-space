import secrets
import string
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

TICKET_CODE_LENGTH = 12
TICKET_CODE_ALPHABET = string.ascii_uppercase + string.digits


def generate_ticket_code() -> str:
    return "".join(
        secrets.choice(TICKET_CODE_ALPHABET)
        for position in range(TICKET_CODE_LENGTH)
    )


class Registration(models.Model):
    """A user's registration for an event."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        CANCELLED = "cancelled", _("Cancelled")
        ATTENDED = "attended", _("Attended")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="registrations",
        verbose_name=_("user"),
    )
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.PROTECT,
        related_name="registrations",
        verbose_name=_("event"),
    )
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("registration")
        verbose_name_plural = _("registrations")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=("user", "event"),
                name="unique_user_event_registration",
            )
        ]

    def clean(self) -> None:
        super().clean()

        if not self._state.adding or not self.event_id:
            return

        event = self.event

        if event.status != event.Status.PUBLISHED:
            raise ValidationError(
                {"event": _("You can only register for published events.")}
            )

        if event.starts_at <= timezone.now():
            raise ValidationError(
                {
                    "event": _(
                        "You cannot register for an event "
                        "that has already started."
                    )
                }
            )

        taken_seats = event.registrations.exclude(
            status=self.Status.CANCELLED
        ).count()
        if taken_seats >= event.capacity:
            raise ValidationError(
                {"event": _("There are no free seats left for this event.")}
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        is_new = self._state.adding
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                Ticket.objects.create(registration=self)

    def __str__(self) -> str:
        return f"{self.user} -> {self.event} ({self.status})"


class Ticket(models.Model):
    """Ticket issued for a registration."""

    class Status(models.TextChoices):
        VALID = "valid", _("Valid")
        USED = "used", _("Used")
        VOID = "void", _("Void")

    registration = models.OneToOneField(
        Registration,
        on_delete=models.PROTECT,
        related_name="ticket",
        verbose_name=_("registration"),
    )
    code = models.CharField(_("code"), max_length=20, unique=True, blank=True)
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=Status.choices,
        default=Status.VALID,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("ticket")
        verbose_name_plural = _("tickets")

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.code:
            code = generate_ticket_code()
            while Ticket.objects.filter(code=code).exists():
                code = generate_ticket_code()
            self.code = code
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"Ticket {self.code} ({self.status})"
