from django.core.cache import cache

from apps.events.models import Event
from apps.registrations.models import Registration

FREE_SEATS_CACHE_KEY = "registrations:free_seats:{event_id}"
FREE_SEATS_CACHE_TIMEOUT = 5 * 60
NO_SEATS = 0


def free_seats_key(event_id: int) -> str:
    return FREE_SEATS_CACHE_KEY.format(event_id=event_id)


def get_free_seats(event: Event) -> int:
    key = free_seats_key(event.id)
    free_seats = cache.get(key)
    if free_seats is None:
        taken_seats = (
            Registration.objects.filter(event=event)
            .exclude(status=Registration.Status.CANCELLED)
            .count()
        )
        free_seats = max(event.capacity - taken_seats, NO_SEATS)
        cache.set(key, free_seats, FREE_SEATS_CACHE_TIMEOUT)
    return free_seats


def reset_free_seats(event_id: int) -> None:
    cache.delete(free_seats_key(event_id))
