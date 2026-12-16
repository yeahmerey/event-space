from django.contrib import admin
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from .models import Registration, Ticket


class TicketInline(admin.StackedInline):
    model = Ticket
    extra = 0
    max_num = 1
    can_delete = False
    fields = ("code", "status", "created_at")
    readonly_fields = ("code", "created_at")


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "event", "status", "created_at")
    list_filter = ("status", "event", "created_at")
    search_fields = ("user__email", "event__title")
    list_select_related = ("user", "event")
    autocomplete_fields = ("user", "event")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    inlines = (TicketInline,)
    fieldsets = (
        (_("Registration"), {"fields": ("user", "event", "status")}),
        (_("Dates"), {"fields": ("created_at",)}),
    )


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "registration", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = (
        "code",
        "registration__user__email",
        "registration__event__title",
    )
    list_select_related = ("registration__user", "registration__event")
    readonly_fields = ("code", "registration", "created_at")
    fieldsets = (
        (_("Ticket"), {"fields": ("code", "registration", "status")}),
        (_("Dates"), {"fields": ("created_at",)}),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False
