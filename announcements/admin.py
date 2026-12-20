from django.contrib import admin

from .models import Announcement


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ["title", "company", "author", "department", "pinned", "created_at"]
    list_filter = ["pinned", "company"]
    search_fields = ["title", "body"]
