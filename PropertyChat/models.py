import uuid
from django.conf import settings
from django.db import models


def generate_thread_id():
    return f"th_{uuid.uuid4().hex[:16]}"


class PropertyChatThread(models.Model):
    """
    Interactive two-way chat conversation thread between a Buyer and a Property Lister
    (Owner, Builder, or Builder Agent) regarding a specific property listing or builder project.
    """
    PROPERTY_TYPE_LISTING = "LISTING"
    PROPERTY_TYPE_PROJECT = "PROJECT"
    PROPERTY_TYPE_CHOICES = [
        (PROPERTY_TYPE_LISTING, "Property Listing"),
        (PROPERTY_TYPE_PROJECT, "Builder Project"),
    ]

    STATUS_ACTIVE = "ACTIVE"
    STATUS_ARCHIVED = "ARCHIVED"
    STATUS_BLOCKED = "BLOCKED"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_ARCHIVED, "Archived"),
        (STATUS_BLOCKED, "Blocked"),
    ]

    thread_id = models.CharField(
        max_length=64,
        unique=True,
        default=generate_thread_id,
        db_index=True,
    )
    property_id = models.CharField(max_length=50, db_index=True)  # LST... or PRJ...
    property_type = models.CharField(
        max_length=20,
        choices=PROPERTY_TYPE_CHOICES,
        default=PROPERTY_TYPE_LISTING,
        db_index=True,
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_property_chat_threads",
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="seller_property_chat_threads",
    )
    seller_role = models.CharField(
        max_length=30,
        help_text="OWNER, BUILDER, BUILDER_AGENT",
        db_index=True,
    )

    # Snapshot metadata for high-performance property-wise listing
    property_title = models.CharField(max_length=255, blank=True, default="")
    property_price = models.CharField(max_length=50, blank=True, default="")
    property_image = models.CharField(max_length=500, blank=True, default="")
    property_city = models.CharField(max_length=100, blank=True, default="")
    property_locality = models.CharField(max_length=255, blank=True, default="")

    buyer_name = models.CharField(max_length=150, blank=True, default="")
    buyer_phone = models.CharField(max_length=25, blank=True, default="")
    buyer_email = models.EmailField(blank=True, default="")

    seller_name = models.CharField(max_length=150, blank=True, default="")
    seller_phone = models.CharField(max_length=25, blank=True, default="")

    buyer_contact_shared = models.BooleanField(
        default=False,
        help_text="True if buyer explicitly shared their contact details in this chat",
    )
    seller_contact_shared = models.BooleanField(
        default=False,
        help_text="True if seller explicitly shared contact details or listing opted into sharing",
    )

    # Local clear / delete chat flags (independent for buyer and seller)
    buyer_cleared_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when buyer cleared history; messages before this are hidden for buyer",
    )
    seller_cleared_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when seller cleared history; messages before this are hidden for seller",
    )
    buyer_deleted = models.BooleanField(
        default=False,
        help_text="True if buyer deleted conversation from their My Chat list",
    )
    seller_deleted = models.BooleanField(
        default=False,
        help_text="True if seller deleted conversation from their My Chat list",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
        db_index=True,
    )
    last_message_text = models.TextField(blank=True, default="")
    last_message_sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    last_message_at = models.DateTimeField(auto_now_add=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Property Chat Thread"
        verbose_name_plural = "Property Chat Threads"
        constraints = [
            models.UniqueConstraint(
                fields=["property_id", "buyer"],
                name="unique_buyer_property_thread",
            )
        ]
        indexes = [
            models.Index(fields=["buyer", "-updated_at"], name="idx_pct_buyer_updated"),
            models.Index(fields=["seller", "-updated_at"], name="idx_pct_seller_updated"),
            models.Index(fields=["property_id", "-updated_at"], name="idx_pct_prop_updated"),
        ]

    def __str__(self):
        return f"Thread {self.thread_id} - {self.property_id} ({self.buyer} <-> {self.seller})"


class PropertyChatMessage(models.Model):
    """
    Individual message sent within a PropertyChatThread.
    """
    thread = models.ForeignKey(
        PropertyChatThread,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_property_chat_messages",
    )
    sender_role = models.CharField(max_length=30)  # BUYER, OWNER, BUILDER, BUILDER_AGENT
    text = models.TextField()
    is_system_generated = models.BooleanField(
        default=False,
        help_text="True if auto-generated greeting when buyer clicks Send Message",
    )
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    attachment_url = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Property Chat Message"
        verbose_name_plural = "Property Chat Messages"
        indexes = [
            models.Index(fields=["thread", "created_at"], name="idx_pcm_thread_created"),
            models.Index(fields=["thread", "is_read"], name="idx_pcm_thread_is_read"),
        ]

    def __str__(self):
        return f"[{self.sender_role}] Msg #{self.id} on {self.thread.thread_id}: {self.text[:30]}"
