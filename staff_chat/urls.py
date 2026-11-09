
from django.urls import path

from staff_chat import views

app_name = "staff_chat"

urlpatterns = [
    # Staff and HR chat dashboard
    path("", views.chat_inbox, name="inbox"),

    # Private staff conversations
    path("dm/<int:user_id>/", views.open_dm, name="open_dm"),
    path(
        "dm/<int:user_id>/open/",
        views.open_dm,
        name="open_dm_post",
    ),
    path(
        "dm/conversation/<int:conversation_id>/",
        views.dm_conversation,
        name="dm_conversation",
    ),

    # Group conversations
    path("groups/", views.group_list, name="group_list"),
    path("groups/create/", views.create_group, name="create_group"),
    path(
        "groups/<int:group_id>/",
        views.group_conversation,
        name="group_conversation",
    ),
    path(
        "groups/<int:group_id>/members/add/",
        views.add_group_member,
        name="add_group_member",
    ),
    path(
        "groups/<int:group_id>/members/<int:user_id>/remove/",
        views.remove_group_member,
        name="remove_group_member",
    ),

    # Separate HR-only DM monitoring
    path(
        "monitoring/",
        views.monitoring_dashboard,
        name="monitoring_dashboard",
    ),
    path(
        "monitoring/dm/<int:conversation_id>/",
        views.monitor_dm,
        name="monitor_dm",
    ),
]
