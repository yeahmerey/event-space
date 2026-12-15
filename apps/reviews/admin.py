from django.contrib import admin

from .models import Review, ReviewReply


class ReviewReplyInline(admin.TabularInline):
    model = ReviewReply
    extra = 0
    fields = ("author", "content", "created_at")
    readonly_fields = ("created_at",)
    autocomplete_fields = ("author",)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "event", "user", "rating", "created_at")
    list_select_related = ("event", "user")
    search_fields = ("event__title", "user__email", "comment")
    list_filter = ("rating", "created_at")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("event", "user")
    inlines = (ReviewReplyInline,)


@admin.register(ReviewReply)
class ReviewReplyAdmin(admin.ModelAdmin):
    list_display = ("id", "review", "author", "created_at")
    list_select_related = ("review__event", "review__user", "author")
    search_fields = ("review__event__title", "author__email", "content")
    list_filter = ("created_at",)
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("review", "author")
