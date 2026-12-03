from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Count, Q 

from apps.categories.models import Category
from apps.events.models import Event

@shared_task
def notify_organizers_new_category(category_id: int) -> str :
    category = Category.objects.get(id=category_id)

    emails=list(
        Event.objects
        .exclude(organizer__email="")
        .values_list("organizer__email", flat=True)
        .distinct()
    )
    if emails:
        send_mail(
            subject=f"New category: {category.name}",
            message=f"A new event category has been created: {category.name}", 
            from_email=settings.DEFAULT_FROM_EMAIL, 
            recipient_list=emails, 
            fail_silently=False, 
        )
    return f"Notified {len(emails)} organizers about {category.name}. "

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

    cache.set("popular_categories", popular_categories, timeout=600)

    return f"Updated popular categories: {len(popular_categories)}"
