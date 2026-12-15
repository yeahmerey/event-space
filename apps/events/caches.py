from uuid import uuid4

from django.core.cache import cache

PUBLIC_EVENTS_VERSION = "events:public:version"


def public_events_version() -> str:
    return cache.get_or_set(PUBLIC_EVENTS_VERSION, lambda: uuid4().hex, None)


def invalidate_public_events() -> None:
    cache.delete(PUBLIC_EVENTS_VERSION)
