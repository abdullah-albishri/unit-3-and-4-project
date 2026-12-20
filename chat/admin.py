from django.contrib import admin
from .models import Conversation, Message


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("id", "company", "name", "is_group", "updated_at")
    list_filter = ("company", "is_group")
    search_fields = ("name", "company__name", "participants__email")
    filter_horizontal = ("participants",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "sender", "short_text", "created_at")
    list_filter = ("created_at",)
    search_fields = ("text", "sender__email")
    readonly_fields = ("created_at",)

    @admin.display(description="نص الرسالة")
    def short_text(self, obj):
        return obj.text[:80]
