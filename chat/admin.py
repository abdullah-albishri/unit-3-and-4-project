from django.contrib import admin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    fields = ["sender", "text", "created_at"]
    readonly_fields = ["created_at"]
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ["__str__", "company", "is_group", "updated_at"]
    list_filter = ["is_group", "company"]
    inlines = [MessageInline]
