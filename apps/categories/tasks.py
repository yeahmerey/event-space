from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Count, Q
from django.contrib.auth import get_user_model
from django.utils.translation import gettext as _, override
from apps.categories.models import Category
from apps.events.models import Event
from apps.categories.constants import (
    POPULAR_CATEGORIES_CACHE_KEY,
)


@shared_task
def notify_organizers_new_category(category_id: int) -> str:
    category = Category.objects.get(id=category_id)

    User = get_user_model()
    organizers = User.objects.filter(
        id__in=Event.objects.values("organizer_id")
    ).exclude(email="")

    for user in organizers:
        with override(user.preferred_language):
            send_mail(
                subject=_("New category: %(name)s") % {
                    "name": category.name,
                },
                message=_(
                    "A new event category has been "
                    "created: %(name)s"
                ) % {"name": category.name},
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )

    return f"Notified {len(organizers)} organizers."


@shared_task
def update_popular_categories() -> str:
    popular_categories = list(
        Category.objects
        .annotate(
            event_count=Count(
                "events",
                filter=Q(events__status=Event.Status.PUBLISHED),
            )
        )
        .order_by("-event_count", "name")
        .values("id", "name", "slug", "event_count")[:5]
    )

    cache.set(POPULAR_CATEGORIES_CACHE_KEY, popular_categories, timeout=600)

    return f"Updated popular categories: {len(popular_categories)}"
