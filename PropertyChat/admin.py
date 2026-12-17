from django.contrib import admin
from .models import PropertyChatThread, PropertyChatMessage


class PropertyChatMessageInline(admin.TabularInline):
    model = PropertyChatMessage
    extra = 0
    readonly_fields = ["sender", "sender_role", "text", "is_system_generated", "is_read", "read_at", "created_at"]


@admin.register(PropertyChatThread)
class PropertyChatThreadAdmin(admin.ModelAdmin):
    list_display = ["thread_id", "property_id", "property_type", "buyer", "seller", "seller_role", "status", "updated_at"]
    list_filter = ["property_type", "seller_role", "status"]
    search_fields = ["thread_id", "property_id", "buyer_name", "seller_name", "property_title"]
    inlines = [PropertyChatMessageInline]


@admin.register(PropertyChatMessage)
class PropertyChatMessageAdmin(admin.ModelAdmin):
    list_display = ["id", "thread", "sender", "sender_role", "is_system_generated", "is_read", "created_at"]
    list_filter = ["sender_role", "is_system_generated", "is_read"]
    search_fields = ["text", "thread__thread_id", "thread__property_id"]
