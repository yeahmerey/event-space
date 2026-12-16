from django.core.cache import cache
from django.db.models import Count, Q, QuerySet

from apps.events.models import Event
from apps.registrations.models import Registration

FREE_SEATS_CACHE_KEY = "registrations:free_seats:{event_id}"
FREE_SEATS_CACHE_TIMEOUT = 5 * 60
NO_SEATS = 0


def free_seats_key(event_id: int) -> str:
    return FREE_SEATS_CACHE_KEY.format(event_id=event_id)


def events_with_taken_seats() -> QuerySet[Event]:
    """Published events with taken_seats counted by the database."""
    taken_seats = Count(
        "registrations",
        filter=~Q(registrations__status=Registration.Status.CANCELLED),
    )
    return Event.objects.filter(status=Event.Status.PUBLISHED).annotate(
        taken_seats=taken_seats
    )


def get_free_seats(event_id: int) -> dict[str, int] | None:
    """Capacity and free seats of a published event, or None if not found."""
    key = free_seats_key(event_id)
    seats = cache.get(key)
    if seats is None:
        event = (
            events_with_taken_seats()
            .filter(pk=event_id)
            .values("capacity", "taken_seats")
            .first()
        )
        if event is None:
            return None
        seats = {
            "capacity": event["capacity"],
            "free_seats": max(
                event["capacity"] - event["taken_seats"], NO_SEATS
            ),
        }
        cache.set(key, seats, FREE_SEATS_CACHE_TIMEOUT)
    return seats


def reset_free_seats(event_id: int) -> None:
    cache.delete(free_seats_key(event_id))
