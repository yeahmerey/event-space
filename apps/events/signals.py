from typing import Any

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.registrations.models import Registration

from .caches import invalidate_public_events
from .models import Event


@receiver(pre_save, sender=Event)
def remember_previous_event(
    sender: type[Event],
    instance: Event,
    using: str,
    raw: bool = False,
    **kwargs: Any,
) -> None:
    instance.previous_event = None

    if instance.pk and not raw:
        instance.previous_event = (
            Event.objects.using(using)
            .filter(pk=instance.pk)
            .values("status", "starts_at", "venue_id")
            .first()
        )


@receiver(post_save, sender=Event)
def event_saved(
    sender: type[Event],
    instance: Event,
    using: str,
    raw: bool = False,
    **kwargs: Any,
) -> None:
    if raw:
        return

    transaction.on_commit(invalidate_public_events, using=using)
    previous = instance.previous_event

    if not previous or previous["status"] != Event.Status.PUBLISHED:
        return

    if instance.status == Event.Status.CANCELLED:
        kind = "cancelled"
    elif instance.status == Event.Status.PUBLISHED and (
        previous["starts_at"] != instance.starts_at
        or previous["venue_id"] != instance.venue_id
    ):
        kind = "changed"
    else:
        return

    def enqueue() -> None:
        from .tasks import notify_event_participants

        notify_event_participants.delay(instance.pk, kind)

    transaction.on_commit(enqueue, using=using, robust=True)


@receiver(post_delete, sender=Event)
def event_deleted(
    sender: type[Event],
    using: str,
    **kwargs: Any,
) -> None:
    transaction.on_commit(invalidate_public_events, using=using)


@receiver(post_save, sender=Registration)
@receiver(post_delete, sender=Registration)
def registration_changed(sender: type[Registration], using: str,
                         **kwargs: Any) -> None:
    transaction.on_commit(invalidate_public_events, using=using)
