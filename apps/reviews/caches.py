from django.core.cache import cache
from django.db.models import Avg
from apps.reviews.models import Review

RATING_CACHE_KEY = "reviews:average_rating:{event_id}"

RATING_CACHE_TIMEOUT = 5 * 60

def average_rating_key(event_id: int) -> str:
    return RATING_CACHE_KEY.format(event_id=event_id)

def get_average_rating(event_id: int)-> float | None:
    key = average_rating_key(event_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    
    average_rating = Review.objects.filter(event_id=event_id).aggregate(average_rating=Avg("rating"))["rating__avg"]
    cache.set(key, average_rating, RATING_CACHE_TIMEOUT)
    return average_rating
def reset_average_rating(event_id: int) -> None:
    cache.delete(average_rating_key(event_id))
    