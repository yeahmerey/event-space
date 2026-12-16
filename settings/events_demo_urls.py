from django.urls import include, path

from settings.urls import urlpatterns as project_urls

urlpatterns = [
    path("api/", include("apps.events.urls")),
    path("events/", include("apps.events.html_urls")),
    *project_urls,
]
