import json
import logging
import time
from django.core.cache import cache
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PropertyChatThread, PropertyChatMessage
from .serializers import (
    PropertyChatMessageSerializer,
    PropertyChatThreadDetailSerializer,
    PropertyChatSendMessagePayloadSerializer,
    PropertyChatReplyPayloadSerializer,
)
from .services import (
    initiate_or_send_chat_message,
    reply_to_thread,
    mark_thread_messages_as_read,
    get_user_chat_overview_property_wise,
    is_user_authorized_for_thread,
    share_thread_contact,
    record_user_presence,
    get_user_presence,
    get_quick_replies,
    clear_thread_history_for_user,
    delete_thread_for_user,
)
from .throttles import PropertyChatMessageRateThrottle

logger = logging.getLogger(__name__)


class PropertyChatPresencePingView(APIView):
    """
    POST /api/chat/presence/ping/ (alias /api/chat/heartbeat/)
    Client heartbeat ping to keep user marked as 'Online'.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        record_user_presence(request.user)
        return Response({
            "success": True,
            "presence": get_user_presence(request.user),
        }, status=status.HTTP_200_OK)


class PropertyChatMyChatsView(APIView):
    """
    GET /api/chat/my-chats/
    High-performance Property-Wise overview of conversations.
    Supports ?tab=buying or ?tab=selling.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tab = request.query_params.get("tab") or request.query_params.get("mode") or request.query_params.get("type")
        property_id = request.query_params.get("property_id") or request.query_params.get("propertyId") or request.query_params.get("listing_id")
        
        data = get_user_chat_overview_property_wise(
            user=request.user,
            tab=tab,
            property_id=property_id,
        )
        return Response(data, status=status.HTTP_200_OK)


class PropertyChatSendMessageView(APIView):
    """
    POST /api/chat/send-message/
    Initiates chat or sends inquiry message on a property listing or project.
    Strictly requires authenticated user (Buyer). Unauthenticated users cannot chat.
    Payload:
    {
        "property_id": "LST24100001",   // or listingId / projectId
        "message": "Optional custom text" // if omitted, automatically sends dynamic greeting
    }
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [PropertyChatMessageRateThrottle]

    def post(self, request):
        if not request.user or not request.user.is_authenticated:
            return Response(
                {"detail": "Please log in to chat with the property owner or developer."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        serializer = PropertyChatSendMessagePayloadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        property_id = serializer.validated_data["resolved_property_id"]
        custom_message = serializer.validated_data["resolved_message"]
        attachment_url = serializer.validated_data["resolved_attachment"]

        thread, message, is_new = initiate_or_send_chat_message(
            buyer=request.user,
            property_id=property_id,
            custom_message=custom_message,
            attachment_url=attachment_url,
        )

        thread_data = PropertyChatThreadDetailSerializer(thread, context={"request": request}).data
        message_data = PropertyChatMessageSerializer(message, context={"request": request}).data

        return Response({
            "message": "Message sent successfully.",
            "is_new_thread": is_new,
            "thread": thread_data,
            "latest_message": message_data,
        }, status=status.HTTP_201_CREATED)


class PropertyChatThreadDetailView(APIView):
    """
    GET /api/chat/threads/<thread_id>/
    Fetches property details, counterpart information, and chronological messages.
    Supports pagination via ?limit=50&before_id=<id> for scroll-up history.
    Automatically marks unread messages as read unless ?mark_read=false is passed.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).select_related(
            "buyer", "seller"
        ).first()

        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied to view this conversation."}, status=status.HTTP_403_FORBIDDEN)

        # Mark unread messages as read
        mark_read = request.query_params.get("mark_read", "true").lower() in ("true", "1", "yes")
        if mark_read:
            mark_thread_messages_as_read(thread, request.user)

        record_user_presence(request.user)
        data = PropertyChatThreadDetailSerializer(thread, context={"request": request}).data
        return Response(data, status=status.HTTP_200_OK)


class PropertyChatMessageCreateView(APIView):
    """
    GET /api/chat/threads/<thread_id>/messages/
    POST /api/chat/threads/<thread_id>/messages/
    GET: Paginated messages (?limit=50&before_id=<id>).
    POST: Sends a follow-up reply in an existing conversation thread.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [PropertyChatMessageRateThrottle]

    def get(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        try:
            limit = min(max(int(request.query_params.get("limit", 50)), 1), 100)
        except (ValueError, TypeError):
            limit = 50

        before_id = request.query_params.get("before_id")
        qs = thread.chat_messages.all()
        if before_id:
            try:
                qs = qs.filter(id__lt=int(before_id))
            except (ValueError, TypeError):
                pass

        msgs = list(qs.order_by("-created_at")[:limit])
        msgs.reverse()

        serializer = PropertyChatMessageSerializer(msgs, many=True, context={"request": request})
        has_more = False
        if msgs:
            has_more = thread.chat_messages.filter(id__lt=msgs[0].id).exists()

        return Response({
            "thread_id": thread.thread_id,
            "count": len(msgs),
            "total_count": thread.chat_messages.count(),
            "has_more": has_more,
            "oldest_id": msgs[0].id if msgs else None,
            "latest_id": msgs[-1].id if msgs else None,
            "messages": serializer.data,
        }, status=status.HTTP_200_OK)

    def post(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied to send messages in this conversation."}, status=status.HTTP_403_FORBIDDEN)

        serializer = PropertyChatReplyPayloadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        text = serializer.validated_data["resolved_text"]
        attachment_url = serializer.validated_data["resolved_attachment"]

        message = reply_to_thread(
            thread=thread,
            sender=request.user,
            text=text,
            attachment_url=attachment_url,
        )

        # Clear typing state and record presence upon sending message
        cache.delete(f"property_chat_typing:{thread.thread_id}:{request.user.id}")
        record_user_presence(request.user)

        data = PropertyChatMessageSerializer(message, context={"request": request}).data
        return Response({
            "message": "Reply sent successfully.",
            "data": data,
        }, status=status.HTTP_201_CREATED)


class PropertyChatThreadShareContactView(APIView):
    """
    POST /api/chat/threads/<thread_id>/share-contact/
    Allows a user (Buyer or Seller) to explicitly share verified contact details.
    Unmasks phone and email for the counterpart and logs a system notice in the chat.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        th, msg = share_thread_contact(thread, request.user)
        return Response({
            "success": True,
            "message": msg,
            "buyer_contact_shared": th.buyer_contact_shared,
            "seller_contact_shared": th.seller_contact_shared,
        }, status=status.HTTP_200_OK)


class PropertyChatTypingView(APIView):
    """
    POST /api/chat/threads/<thread_id>/typing/
    GET /api/chat/threads/<thread_id>/typing/
    Broadcasts or checks 'User is typing...' indicator in thread.
    Payload: {"is_typing": true/false}
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, resolved_role = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        is_typing = bool(request.data.get("is_typing", True))
        typing_key = f"property_chat_typing:{thread.thread_id}:{request.user.id}"

        if is_typing:
            cache.set(typing_key, {
                "user_id": request.user.id,
                "name": getattr(request.user, "name", "User"),
                "role": resolved_role or "USER",
                "timestamp": time.time(),
            }, timeout=5)
        else:
            cache.delete(typing_key)

        return Response({"success": True, "is_typing": is_typing}, status=status.HTTP_200_OK)

    def get(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        # Look for counterpart typing status
        counterpart_id = thread.seller_id if request.user.pk == thread.buyer_id else thread.buyer_id
        typing_data = cache.get(f"property_chat_typing:{thread.thread_id}:{counterpart_id}")

        return Response({
            "is_typing": bool(typing_data),
            "typing_user": typing_data,
        }, status=status.HTTP_200_OK)


class PropertyChatThreadMarkReadView(APIView):
    """
    POST /api/chat/threads/<thread_id>/read/
    Marks all unread messages received by the user in this thread as read.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        read_count = mark_thread_messages_as_read(thread, request.user)
        return Response({
            "success": True,
            "read_count": read_count,
        }, status=status.HTTP_200_OK)


class PropertyChatThreadArchiveView(APIView):
    """
    POST /api/chat/threads/<thread_id>/archive/
    POST /api/chat/threads/<thread_id>/unarchive/
    Toggles archive status for a conversation thread.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id, action="archive"):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if action == "unarchive":
            thread.status = PropertyChatThread.STATUS_ACTIVE
            msg = "Conversation unarchived successfully."
        else:
            thread.status = PropertyChatThread.STATUS_ARCHIVED
            msg = "Conversation archived successfully."

        thread.save(update_fields=["status", "updated_at"])
        return Response({"success": True, "status": thread.status, "message": msg}, status=status.HTTP_200_OK)


class PropertyChatThreadBlockView(APIView):
    """
    POST /api/chat/threads/<thread_id>/block/
    POST /api/chat/threads/<thread_id>/unblock/
    Blocks or unblocks a conversation thread.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id, action="block"):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        if action == "unblock":
            thread.status = PropertyChatThread.STATUS_ACTIVE
            msg = "Conversation unblocked."
        else:
            thread.status = PropertyChatThread.STATUS_BLOCKED
            msg = "Conversation blocked. No further messages can be sent."

        thread.save(update_fields=["status", "updated_at"])
        return Response({"success": True, "status": thread.status, "message": msg}, status=status.HTTP_200_OK)


class PropertyChatPollView(APIView):
    """
    GET /api/chat/threads/<thread_id>/poll/?since_id=<id>
    Delta-polling endpoint: returns only messages newer than `since_id` and typing status.
    Ideal for lightweight client polling without refetching the entire thread.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, thread_id):
        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        since_id_raw = request.query_params.get("since_id") or request.query_params.get("last_id") or "0"
        try:
            since_id = int(since_id_raw)
        except ValueError:
            since_id = 0

        new_messages = thread.chat_messages.filter(id__gt=since_id).order_by("created_at")
        serializer = PropertyChatMessageSerializer(new_messages, many=True, context={"request": request})

        # Auto-mark read if requested
        if request.query_params.get("mark_read", "true").lower() in ("true", "1", "yes"):
            mark_thread_messages_as_read(thread, request.user)

        latest_id = since_id
        if new_messages.exists():
            latest_id = new_messages.last().id

        # Record user presence
        record_user_presence(request.user)

        # Counterpart presence and typing check
        counterpart_user = thread.seller if request.user.pk == thread.buyer_id else thread.buyer
        counterpart_presence = get_user_presence(counterpart_user)
        typing_data = cache.get(f"property_chat_typing:{thread.thread_id}:{counterpart_user.id}")

        return Response({
            "thread_id": thread.thread_id,
            "status": thread.status,
            "since_id": since_id,
            "latest_id": latest_id,
            "new_count": len(serializer.data),
            "is_typing": bool(typing_data),
            "typing_user": typing_data,
            "counterpart_presence": counterpart_presence,
            "messages": serializer.data,
        }, status=status.HTTP_200_OK)


class PropertyChatStreamView(APIView):
    """
    GET /api/chat/threads/<thread_id>/stream/?token=<jwt_token>&since_id=<id>
    Server-Sent Events (SSE) streaming endpoint for sub-second real-time delivery and typing indicators.
    Native browser EventSource connects here without needing external WebSocket brokers.
    """
    permission_classes = [AllowAny]  # Auth validated via query token or Bearer header

    def get(self, request, thread_id):
        user = request.user
        if not user or not user.is_authenticated:
            # Check ?token= query param for native EventSource
            token_str = request.query_params.get("token")
            if token_str:
                from LoginAccess.authentication import resolve_user_from_access_token
                user = resolve_user_from_access_token(token_str)

        if not user or not user.is_authenticated:
            return Response({"detail": "Authentication required for chat stream."}, status=status.HTTP_401_UNAUTHORIZED)

        thread = PropertyChatThread.objects.filter(thread_id=thread_id).first()
        if not thread:
            return Response({"detail": "Conversation thread not found."}, status=status.HTTP_404_NOT_FOUND)

        is_auth, _ = is_user_authorized_for_thread(thread, user)
        if not is_auth:
            return Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)

        since_id_raw = (
            request.query_params.get("since_id")
            or request.META.get("HTTP_LAST_EVENT_ID")
            or "0"
        )
        try:
            start_since_id = int(since_id_raw)
        except ValueError:
            start_since_id = 0

        counterpart_id = thread.seller_id if user.pk == thread.buyer_id else thread.buyer_id

        def event_stream():
            current_last_id = start_since_id
            last_typing_state = False
            # Yield initial connection confirmation
            yield f": connected to thread {thread.thread_id}\n\n"

            # Stream for at most 4 seconds, then cleanly close to release WSGI worker thread.
            # (WebSockets at ws/chat/<thread_id>/ should be used for persistent real-time streaming)
            start_time = time.time()
            MAX_SSE_DURATION = 4.0
            while time.time() - start_time < MAX_SSE_DURATION:
                new_msgs = list(PropertyChatMessage.objects.filter(
                    thread=thread,
                    id__gt=current_last_id,
                ).order_by("created_at"))

                if new_msgs:
                    for msg in new_msgs:
                        current_last_id = msg.id
                        msg_payload = {
                            "id": msg.id,
                            "thread_id": thread.thread_id,
                            "sender_id": msg.sender_id,
                            "sender_role": msg.sender_role,
                            "is_me": msg.sender_id == user.id,
                            "text": msg.text,
                            "attachment_url": msg.attachment_url,
                            "is_read": msg.is_read,
                            "created_at": msg.created_at.isoformat(),
                        }
                        yield f"id: {msg.id}\nevent: message\ndata: {json.dumps(msg_payload)}\n\n"
                    # Mark read
                    thread.chat_messages.filter(id__lte=current_last_id, is_read=False).exclude(sender=user).update(is_read=True)
                    # Release worker thread immediately after delivering new messages
                    break

                # Check typing status of counterpart
                typing_data = cache.get(f"property_chat_typing:{thread.thread_id}:{counterpart_id}")
                is_now_typing = bool(typing_data)
                if is_now_typing != last_typing_state:
                    last_typing_state = is_now_typing
                    typing_payload = {
                        "is_typing": is_now_typing,
                        "typing_user": typing_data,
                    }
                    yield f"event: typing\ndata: {json.dumps(typing_payload)}\n\n"

                if not new_msgs and is_now_typing == last_typing_state:
                    # Heartbeat ping
                    yield ": ping\n\n"

                time.sleep(1.0)

        response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache, no-transform"
        response["X-Accel-Buffering"] = "no"
        response["X-Preferred-Protocol"] = f"WebSocket: ws/chat/{thread.thread_id}/"
        return response


class PropertyChatUnreadCountView(APIView):
    """
    GET /api/chat/unread-count/
    Returns total count of unread messages across all threads for navbar badge.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        threads_as_buyer = PropertyChatThread.objects.filter(buyer=user).values_list("id", flat=True)
        threads_as_seller = PropertyChatThread.objects.filter(seller=user).values_list("id", flat=True)
        all_thread_ids = set(list(threads_as_buyer) + list(threads_as_seller))

        unread_count = PropertyChatMessage.objects.filter(
            thread_id__in=all_thread_ids,
            is_read=False,
        ).exclude(sender=user).count()

        return Response({
            "unread_count": unread_count,
        }, status=status.HTTP_200_OK)


class PropertyChatThreadListView(APIView):
    """
    GET /api/chat/threads/
    Returns flat list of threads ordered by latest activity.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        mode = request.query_params.get("tab") or ("buying" if user.role == "BUYER" else "selling")
        
        if mode == "buying":
            threads = PropertyChatThread.objects.filter(buyer=user)
        else:
            threads = PropertyChatThread.objects.filter(seller=user)

        threads = threads.select_related("buyer", "seller").order_by("-updated_at")
        serializer = PropertyChatThreadDetailSerializer(threads, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class PropertyChatQuickRepliesView(APIView):
    """
    GET /api/chat/quick-replies/
    GET /api/chat/threads/<thread_id>/quick-replies/
    Returns high-converting quick reply chips based on role and property context.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, thread_id=None):
        thread = None
        if thread_id:
            thread = get_object_or_404(PropertyChatThread, thread_id=thread_id)
            is_auth, _ = is_user_authorized_for_thread(thread, request.user)
            if not is_auth:
                return Response({"detail": "Not authorized."}, status=status.HTTP_403_FORBIDDEN)

        role = request.query_params.get("role")
        replies = get_quick_replies(user=request.user, role=role, thread=thread)
        return Response({
            "success": True,
            "role": "SELLER" if (thread and request.user.pk != thread.buyer_id) else (role or getattr(request.user, "role", "BUYER")),
            "quick_replies": replies,
        }, status=status.HTTP_200_OK)


class PropertyChatClearThreadView(APIView):
    """
    POST /api/chat/threads/<thread_id>/clear/
    Clears message history locally for the requesting user (does not affect counterpart).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        thread = get_object_or_404(PropertyChatThread, thread_id=thread_id)
        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Not authorized."}, status=status.HTTP_403_FORBIDDEN)

        side, cleared_at = clear_thread_history_for_user(thread, request.user)
        return Response({
            "success": True,
            "message": f"Chat history cleared for your account ({side.lower()}).",
            "thread_id": thread.thread_id,
            "cleared_at": cleared_at.isoformat(),
        }, status=status.HTTP_200_OK)


class PropertyChatDeleteThreadView(APIView):
    """
    POST /api/chat/threads/<thread_id>/delete/ (and alias DELETE /api/chat/threads/<thread_id>/)
    Hides the conversation thread from the requesting user's 'My Chat' list.
    If counterpart sends a new message later, the thread will automatically reappear.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        return self._delete(request, thread_id)

    def delete(self, request, thread_id):
        return self._delete(request, thread_id)

    def _delete(self, request, thread_id):
        thread = get_object_or_404(PropertyChatThread, thread_id=thread_id)
        is_auth, _ = is_user_authorized_for_thread(thread, request.user)
        if not is_auth:
            return Response({"detail": "Not authorized."}, status=status.HTTP_403_FORBIDDEN)

        side, cleared_at = delete_thread_for_user(thread, request.user)
        return Response({
            "success": True,
            "message": f"Conversation deleted from your chat list ({side.lower()}).",
            "thread_id": thread.thread_id,
        }, status=status.HTTP_200_OK)

