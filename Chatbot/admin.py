from django.contrib import admin
from .models import ChatSession, ChatMessage


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ["sender", "text", "intent", "is_helpful", "feedback_notes", "payload", "created_at"]
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ["session_id", "visitor_name", "visitor_phone", "user", "is_active", "created_at", "updated_at"]
    search_fields = ["session_id", "visitor_name", "visitor_phone", "visitor_email"]
    list_filter = ["is_active", "created_at"]
    inlines = [ChatMessageInline]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ["session", "sender", "intent", "is_helpful", "text_preview", "created_at"]
    list_filter = ["sender", "intent", "is_helpful", "created_at"]
    search_fields = ["text", "feedback_notes", "session__session_id", "session__visitor_name", "session__visitor_phone"]

    def text_preview(self, obj):
        return obj.text[:60] + "..." if len(obj.text) > 60 else obj.text
    text_preview.short_description = "Message"
