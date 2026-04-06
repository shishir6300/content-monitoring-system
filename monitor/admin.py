from django.contrib import admin
from .models import Keyword, ContentItem, Flag


@admin.register(Keyword)
class KeywordAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "created_at"]
    search_fields = ["name"]


@admin.register(ContentItem)
class ContentItemAdmin(admin.ModelAdmin):
    list_display = ["id", "title", "source", "last_updated"]
    search_fields = ["title", "body"]
    list_filter = ["source"]


@admin.register(Flag)
class FlagAdmin(admin.ModelAdmin):
    list_display = ["id", "keyword", "content_item", "score", "status", "suppressed_at_content_version", "updated_at"]
    list_filter = ["status", "keyword"]
    search_fields = ["keyword__name", "content_item__title"]
    readonly_fields = ["suppressed_at_content_version", "created_at", "updated_at"]
