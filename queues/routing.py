from django.urls import path

from queues.consumers import CustomerQueueConsumer
from queues.staff_consumers import StaffQueueConsumer
from queues.tv_consumers import TVQueueConsumer
from queues.tv_consumers import TVQueueConsumer, HospitalTVQueueConsumer

websocket_urlpatterns = [
    path(
        "ws/queue/<uuid:visit_id>/",
        CustomerQueueConsumer.as_asgi(),
        name="customer_queue_ws",
    ),
    path(
        "ws/staff/queue/<int:counter_id>/",
        StaffQueueConsumer.as_asgi(),
        name="staff_queue_ws",
    ),
    path(
        "ws/tv/queue/<slug:business_slug>/<int:department_id>/",
        TVQueueConsumer.as_asgi(),
        name="tv_queue_ws",
    ),
    path(
        "ws/tv/queue/<slug:business_slug>/all/",
        HospitalTVQueueConsumer.as_asgi(),
        name="hospital_tv_queue_ws",
    ),
]