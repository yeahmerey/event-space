
from django.contrib.admin import ModelAdmin, register
from django.http import HttpRequest

from apps.venues.models import Venue


@register(Venue)
class VenueAdmin(ModelAdmin):
    """Venue model admin configuration."""

    # Display columns in the list view of the admin interface
    list_display = (
        "id",
        "name",
        "city",
        "address",
        "capacity",
        "is_active",
        "created_at",
    )

    # Specify which columns should be clickable links in the list view
    list_display_links = (
        "id",
        "name",
    )

    # After filtering venues by city, availability, and creation date.
    list_filter = (
        "city",
        "is_active",
        "created_at",
    )

    # Enable search by venue-related fields.
    search_fields = (
        "id",
        "name",
        "address",
        "city",
    )

    # These fields cannot be edited in the admin interface.
    readonly_fields = (
        "id",
        "created_at",
    )

    # Define the fields displayed in the edit form of the admin interface
    fields = (
        "id",
        "name",
        "address",
        "city",
        "capacity",
        "is_active",
        "created_at",
    )

    # Sort venues by city and then by name in ascending order in the admin
    # interface
    ordering = (
        "city",
        "name",
    )

    list_per_page = 25
    list_max_show_all = 100
    empty_value_display = "—"

    # Allow changing the 'is_active' status directly from the list view of
    # the admin interface.
    list_editable = (
        "is_active",
    )

    save_on_top = True
    show_full_result_count = True

    actions_on_top = True
    actions_on_bottom = True

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: Venue | None = None,
    ) -> tuple[str, ...]:
        """Return fields that cannot be edited."""
        return self.readonly_fields
