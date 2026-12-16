import os 

from celery import Celery
from settings.conf import ENV_ID
from celery.schedules import crontab
os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE", 
    f"settings.env.{ENV_ID}"
)

app = Celery("event-space")
app.config_from_object(
    "django.conf:settings", 
    namespace="CELERY"
)
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "remind-incomplete-profiles-every-week": {
        "task": "apps.auths.tasks.remind_incomplete_profiles",
        "schedule": crontab(day_of_week=1, hour=9, minute=30),
    },
    "update-popular-categories-every-5-minutes": {
        "task": "apps.categories.tasks.update_popular_categories",
        "schedule": crontab(minute="*/5"),
    },
    "generate-venue-report-every-day": {
        "task": "apps.venues.tasks.generate_venue_occupancy_report",
        "schedule": crontab(hour=9, minute=0),
    },
    "send-event-reminders-every-day": {
        "task": "apps.registrations.tasks.send_event_reminders",
        "schedule": crontab(hour=10, minute=0),
    },
    "complete-past-events-every-5-minutes": {
        "task": "apps.events.tasks.complete_past_events",
        "schedule": crontab(minute="*/5")
    }, 
    "ask-for-review-every-day": {
        "task": "apps.reviews.tasks.ask_for_review_for_yesterdays_events",
        "schedule": crontab(hour=11, minute=0),
    },
}