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
}