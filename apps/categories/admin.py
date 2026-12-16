
from django.contrib.admin import ModelAdmin, register, display
from django.http import HttpRequest

from apps.categories.models import Category
from django.utils.translation import gettext_lazy as _


@register(Category)
class CategoryAdmin(ModelAdmin):
    """Category model admin configuration."""

    # Define columns to display in the list view of the admin interface
    list_display = (
        "id",
        "name",
        "slug",
        "description_preview",
    )
    # Specify which columns should be clickable links in the list view
    list_display_links = (
        "id",
        "name",
    )
    # Enable search functionality for the specified fields in the admin
    # interface
    search_fields = (
        "id",
        "name",
        "slug",
        "description",
    )
    # Prevent admin from changing the primary key
    readonly_fields = (
        "id",
    )
    # Define the fields displayed in the edit form of the admin interface
    fields = (
        "id",
        "name",
        "slug",
        "description",
    )
    # Sort categories by name in ascending order in the admin interface
    ordering = (
        "name",
    )
    # Configure pagination and list display behavior.
    list_per_page = 25
    list_max_show_all = 100
    empty_value_display = "—"

    # Automatically generate the slug from the category name when creating
    # a new category in the admin interface
    prepopulated_fields = {
        "slug": ("name",),
    }

    save_on_top = True
    show_full_result_count = True

    @staticmethod
    @display(description=_("Description"))
    def description_preview(obj: Category) -> str:
        """Return a short description for the list page."""
        if not obj.description:
            return "—"

        if len(obj.description) > 60:
            return f"{obj.description[:60]}..."

        return obj.description

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: Category | None = None,
    ) -> tuple[str, ...]:
        """Make the slug read-only after the object is created."""
        if obj is not None:
            return self.readonly_fields + ("slug",)

        return self.readonly_fields

    def get_prepopulated_fields(
            self,
            request: HttpRequest,
            obj: Category | None = None,
    ) -> dict[str, tuple[str, ...]]:
        """
        Disable automatic slug generation on the edit page.
        Slug prepopulation is only enabled when creating a new category.
        """
        if obj is not None:
            return {}

        return self.prepopulated_fields
