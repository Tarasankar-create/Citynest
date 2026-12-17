from django.urls import path
from .views import (
    PropertyChatMyChatsView,
    PropertyChatSendMessageView,
    PropertyChatThreadDetailView,
    PropertyChatMessageCreateView,
    PropertyChatThreadMarkReadView,
    PropertyChatThreadArchiveView,
    PropertyChatThreadBlockView,
    PropertyChatThreadShareContactView,
    PropertyChatTypingView,
    PropertyChatPresencePingView,
    PropertyChatPollView,
    PropertyChatStreamView,
    PropertyChatUnreadCountView,
    PropertyChatThreadListView,
    PropertyChatQuickRepliesView,
    PropertyChatClearThreadView,
    PropertyChatDeleteThreadView,
)

urlpatterns = [
    # Property-wise My Chat view
    path("", PropertyChatMyChatsView.as_view(), name="chat-root"),
    path("chat/", PropertyChatMyChatsView.as_view(), name="chat-overview"),
    path("my-chats/", PropertyChatMyChatsView.as_view(), name="chat-my-chats"),

    # Quick Replies / Canned chips
    path("quick-replies/", PropertyChatQuickRepliesView.as_view(), name="chat-quick-replies"),

    # Presence & Heartbeat
    path("presence/ping/", PropertyChatPresencePingView.as_view(), name="chat-presence-ping"),
    path("heartbeat/", PropertyChatPresencePingView.as_view(), name="chat-heartbeat"),

    # Buyer initiates chat or sends dynamic message on a property / project
    path("send-message/", PropertyChatSendMessageView.as_view(), name="chat-send-message"),
    path("initiate/", PropertyChatSendMessageView.as_view(), name="chat-initiate"),

    # Unread messages counter (for navbar / tab badges)
    path("unread-count/", PropertyChatUnreadCountView.as_view(), name="chat-unread-count"),

    # Linear thread list
    path("threads/", PropertyChatThreadListView.as_view(), name="chat-threads"),

    # Real-time SSE streaming & delta polling
    path("threads/<str:thread_id>/stream/", PropertyChatStreamView.as_view(), name="chat-thread-stream"),
    path("threads/<str:thread_id>/poll/", PropertyChatPollView.as_view(), name="chat-thread-poll"),

    # Quick replies for thread
    path("threads/<str:thread_id>/quick-replies/", PropertyChatQuickRepliesView.as_view(), name="chat-thread-quick-replies"),

    # Clear and Delete conversation (for me)
    path("threads/<str:thread_id>/clear/", PropertyChatClearThreadView.as_view(), name="chat-thread-clear"),
    path("threads/<str:thread_id>/delete/", PropertyChatDeleteThreadView.as_view(), name="chat-thread-delete"),

    # Typing indicator
    path("threads/<str:thread_id>/typing/", PropertyChatTypingView.as_view(), name="chat-thread-typing"),

    # Contact Privacy & Unmasking
    path("threads/<str:thread_id>/share-contact/", PropertyChatThreadShareContactView.as_view(), name="chat-thread-share-contact"),

    # Archiving & Blocking
    path("threads/<str:thread_id>/archive/", PropertyChatThreadArchiveView.as_view(), {"action": "archive"}, name="chat-thread-archive"),
    path("threads/<str:thread_id>/unarchive/", PropertyChatThreadArchiveView.as_view(), {"action": "unarchive"}, name="chat-thread-unarchive"),
    path("threads/<str:thread_id>/block/", PropertyChatThreadBlockView.as_view(), {"action": "block"}, name="chat-thread-block"),
    path("threads/<str:thread_id>/unblock/", PropertyChatThreadBlockView.as_view(), {"action": "unblock"}, name="chat-thread-unblock"),

    # Individual thread detail, chronological messages, replies, and read receipts
    path("threads/<str:thread_id>/", PropertyChatThreadDetailView.as_view(), name="chat-thread-detail"),
    path("threads/<str:thread_id>/messages/", PropertyChatMessageCreateView.as_view(), name="chat-thread-message-create"),
    path("threads/<str:thread_id>/reply/", PropertyChatMessageCreateView.as_view(), name="chat-thread-reply"),
    path("threads/<str:thread_id>/read/", PropertyChatThreadMarkReadView.as_view(), name="chat-thread-mark-read"),
]
