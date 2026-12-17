import uuid
from django.conf import settings
from django.db import models


def generate_session_id():
    return f"chat_{uuid.uuid4().hex[:16]}"


class ChatSession(models.Model):
    """Stores user / visitor chat sessions and context (e.g. current property, filters)."""
    session_id = models.CharField(
        max_length=100,
        unique=True,
        default=generate_session_id,
        db_index=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chat_sessions",
    )
    visitor_name = models.CharField(max_length=150, blank=True, default="")
    visitor_phone = models.CharField(max_length=25, blank=True, default="")
    visitor_email = models.EmailField(blank=True, default="")
    context_data = models.JSONField(
        default=dict,
        blank=True,
        help_text="Stores current property_id, project_id, city, or pending form state.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Chat Session"
        verbose_name_plural = "Chat Sessions"

    def __str__(self):
        name = self.visitor_name or (self.user.username if self.user else "Anonymous")
        return f"Session {self.session_id} ({name})"


class ChatMessage(models.Model):
    """Individual conversation message between user and bot."""
    SENDER_USER = "user"
    SENDER_BOT = "bot"
    SENDER_CHOICES = [
        (SENDER_USER, "User"),
        (SENDER_BOT, "Bot"),
    ]

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.CharField(max_length=10, choices=SENDER_CHOICES, default=SENDER_USER)
    text = models.TextField()
    intent = models.CharField(
        max_length=60,
        blank=True,
        default="",
        help_text="Detected intent: property_search, lead_capture, site_visit, price_trends, news, service_booking, loan_calculator, faq, greeting, general",
    )
    payload = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured data: property cards, EMI results, trend stats, quick replies.",
    )
    is_helpful = models.BooleanField(
        null=True,
        blank=True,
        help_text="User rating: True=helpful, False=not helpful",
    )
    feedback_notes = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Optional feedback note or comment",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Chat Message"
        verbose_name_plural = "Chat Messages"
        indexes = [
            models.Index(fields=["session", "created_at"], name="idx_chatmsg_session_created"),
            models.Index(fields=["session", "sender"], name="idx_chatmsg_session_sender"),
        ]

    def __str__(self):
        return f"[{self.sender.upper()}] {self.session.session_id}: {self.text[:40]}"
