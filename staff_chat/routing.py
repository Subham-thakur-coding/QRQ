
from django.urls import path

from staff_chat.consumers import (
    StaffDMConsumer,
    StaffGroupConsumer,
    StaffPresenceConsumer,
)

websocket_urlpatterns = [
    path(
        "ws/chat/dm/<int:conversation_id>/",
        StaffDMConsumer.as_asgi(),
        name="staff_chat_dm_ws",
    ),
    path(
        "ws/chat/groups/<int:group_id>/",
        StaffGroupConsumer.as_asgi(),
        name="staff_chat_group_ws",
    ),
    path(
        "ws/chat/presence/<int:business_id>/",
        StaffPresenceConsumer.as_asgi(),
        name="staff_chat_presence_ws",
    ),
]
