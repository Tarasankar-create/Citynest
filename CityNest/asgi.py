"""
ASGI config for CityNest project with Channels & WebSocket routing.
"""

import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'CityNest.settings')

django_asgi_app = get_asgi_application()

try:
    from channels.routing import ProtocolTypeRouter, URLRouter
    from channels.auth import AuthMiddlewareStack
    import PropertyChat.routing

    application = ProtocolTypeRouter({
        "http": django_asgi_app,
        "websocket": AuthMiddlewareStack(
            URLRouter(
                PropertyChat.routing.websocket_urlpatterns
            )
        ),
    })
except Exception:
    # Graceful fallback to HTTP ASGI if channels is not loaded
    application = django_asgi_app
