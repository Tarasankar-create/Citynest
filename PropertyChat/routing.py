from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r"^ws/chat/(?P<thread_id>[\w\-]+)/$", consumers.PropertyChatConsumer.as_asgi()),
    re_path(r"^ws/property-chat/(?P<thread_id>[\w\-]+)/$", consumers.PropertyChatConsumer.as_asgi()),
]
