import json
import logging
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone

logger = logging.getLogger(__name__)


class PropertyChatConsumer(AsyncJsonWebsocketConsumer):
    """
    Real-time bidirectional WebSocket consumer for PropertyChatThread.
    Provides sub-second message delivery, typing indicators, presence, and read receipts.
    Endpoint: ws://<host>/ws/chat/<thread_id>/?token=<jwt_access_token>
    """

    async def connect(self):
        self.thread_id = self.scope["url_route"]["kwargs"]["thread_id"]
        self.room_group_name = f"chat_{self.thread_id}"

        # Authenticate user from query string or headers
        self.user = await self._authenticate_user()
        if not self.user:
            logger.warning("WebSocket chat rejected: unauthenticated for thread %s", self.thread_id)
            await self.close(code=4001)
            return

        # Check authorization for this thread
        is_authorized = await self._is_user_authorized()
        if not is_authorized:
            logger.warning("WebSocket chat rejected: user %s unauthorized for thread %s", self.user.pk, self.thread_id)
            await self.close(code=4003)
            return

        # Join room group
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

        # Mark counterpart messages as read
        await self._mark_messages_read()

        # Broadcast user connected presence
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                "type": "chat.presence",
                "user_id": self.user.pk,
                "status": "online",
            },
        )

    async def disconnect(self, close_code):
        if hasattr(self, "room_group_name"):
            # Broadcast user disconnected presence
            if hasattr(self, "user") and self.user:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        "type": "chat.presence",
                        "user_id": self.user.pk,
                        "status": "offline",
                    },
                )
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive_json(self, content):
        action = content.get("action", "message")

        if action == "message":
            text = (content.get("text") or "").strip()
            attachment_url = content.get("attachment_url", "")
            if not text and not attachment_url:
                return

            msg_data = await self._save_message(text, attachment_url)
            if msg_data:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        "type": "chat.message",
                        "message": msg_data,
                    },
                )

        elif action == "typing":
            is_typing = bool(content.get("is_typing", True))
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "chat.typing",
                    "user_id": self.user.pk,
                    "user_name": getattr(self.user, "name", "User"),
                    "is_typing": is_typing,
                },
            )

        elif action == "mark_read":
            read_count = await self._mark_messages_read()
            if read_count > 0:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    {
                        "type": "chat.read_receipt",
                        "reader_id": self.user.pk,
                        "thread_id": self.thread_id,
                    },
                )

    # ── Channel layer handlers ──────────────────────────────────────

    async def chat_message(self, event):
        await self.send_json({
            "event": "message",
            "data": event["message"],
        })

    async def chat_typing(self, event):
        # Do not echo back to the sender
        if event["user_id"] != self.user.pk:
            await self.send_json({
                "event": "typing",
                "data": event,
            })

    async def chat_read_receipt(self, event):
        await self.send_json({
            "event": "read_receipt",
            "data": event,
        })

    async def chat_presence(self, event):
        if event["user_id"] != self.user.pk:
            await self.send_json({
                "event": "presence",
                "data": event,
            })

    # ── Database Sync Helpers ────────────────────────────────────────

    @database_sync_to_async
    def _authenticate_user(self):
        # 1. From scope user (if session/auth middleware already set)
        scope_user = self.scope.get("user")
        if scope_user and getattr(scope_user, "is_authenticated", False):
            return scope_user

        # 2. From query string ?token=<jwt>
        query_string = self.scope.get("query_string", b"").decode("utf-8")
        token = None
        for param in query_string.split("&"):
            if param.startswith("token="):
                token = param.split("=", 1)[1]
                break

        if not token:
            return None

        from LoginAccess.authentication import resolve_user_from_access_token
        return resolve_user_from_access_token(token)

    @database_sync_to_async
    def _is_user_authorized(self):
        from PropertyChat.models import PropertyChatThread
        thread = PropertyChatThread.objects.filter(thread_id=self.thread_id).first()
        if not thread:
            return False
        if getattr(self.user, "is_admin", False) or getattr(self.user, "is_superuser", False):
            return True
        return self.user.pk in (thread.buyer_id, thread.seller_id)

    @database_sync_to_async
    def _save_message(self, text, attachment_url=""):
        from PropertyChat.models import PropertyChatThread, PropertyChatMessage
        thread = PropertyChatThread.objects.filter(thread_id=self.thread_id).first()
        if not thread or thread.status == PropertyChatThread.STATUS_BLOCKED:
            return None

        sender_role = "BUYER" if self.user.pk == thread.buyer_id else thread.seller_role
        msg = PropertyChatMessage.objects.create(
            thread=thread,
            sender=self.user,
            sender_role=sender_role,
            text=text,
            attachment_url=attachment_url or "",
        )

        # Update thread snippet
        thread.last_message_text = text[:200]
        thread.last_message_sender = self.user
        thread.last_message_at = timezone.now()
        thread.status = PropertyChatThread.STATUS_ACTIVE
        thread.buyer_deleted = False
        thread.seller_deleted = False
        thread.save(update_fields=["last_message_text", "last_message_sender", "last_message_at", "status", "buyer_deleted", "seller_deleted", "updated_at"])

        # Dispatch InAppNotification to counterpart
        try:
            from LoginAccess.models import InAppNotification, NotificationType
            recipient = thread.seller if self.user.pk == thread.buyer_id else thread.buyer
            if recipient:
                sender_display = getattr(self.user, "name", None) or sender_role.title()
                title_snippet = (thread.property_title or thread.property_id)[:40]
                recip_tab = "buying" if recipient == thread.buyer else "selling"
                InAppNotification.send_notification(
                    recipient=recipient,
                    title=f"New message from {sender_display} on {title_snippet}",
                    message=text[:100],
                    notification_type=getattr(NotificationType, "CHAT", NotificationType.LEAD),
                    action_url=f"/my-chat?thread_id={thread.thread_id}&property_id={thread.property_id}&tab={recip_tab}",
                    send_push=True,
                )
        except Exception as e:
            logger.warning("Failed to dispatch in-app notification from WebSocket message: %s", e)

        return {
            "id": msg.id,
            "thread_id": thread.thread_id,
            "sender_id": msg.sender_id,
            "sender_role": msg.sender_role,
            "is_me": False,  # Client computes relative to its own user
            "text": msg.text,
            "attachment_url": msg.attachment_url,
            "is_read": msg.is_read,
            "created_at": msg.created_at.isoformat(),
        }

    @database_sync_to_async
    def _mark_messages_read(self):
        from PropertyChat.models import PropertyChatThread
        thread = PropertyChatThread.objects.filter(thread_id=self.thread_id).first()
        if not thread:
            return 0
        return thread.chat_messages.filter(is_read=False).exclude(sender=self.user).update(is_read=True)
