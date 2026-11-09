
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator

from queues.routing import (
    websocket_urlpatterns as queue_websocket_urlpatterns,
)
from staff_chat.routing import (
    websocket_urlpatterns as staff_chat_websocket_urlpatterns,
)


websocket_urlpatterns = [
    *queue_websocket_urlpatterns,
    *staff_chat_websocket_urlpatterns,
]


application = ProtocolTypeRouter({
    "http": django_asgi_app,

    "websocket": AllowedHostsOriginValidator(
        AuthMiddlewareStack(
            URLRouter(websocket_urlpatterns)
        )
    ),
})
