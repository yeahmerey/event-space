from django.urls import include, path

from settings.urls import urlpatterns as project_urls

urlpatterns = [
    path("api/", include("apps.events.api_urls")),
    path("events/", include("apps.events.urls")),
    *project_urls,
]