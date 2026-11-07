
from django.urls import path
from . import views

app_name = "visits"

urlpatterns = [
    path(
        "clinic/<slug:business_slug>/book/",
        views.book_visit,
        name="book",
    ),
    path(
        "my-token/<uuid:visit_id>/",
        views.token_detail,
        name="token",
    ),
    path(
        "my-token/<uuid:visit_id>/snapshot/",
        views.token_snapshot,
        name="token_snapshot",
    ),
    path(
        "my-visits/",
        views.visit_history,
        name="history",
    ),
    path(
        "my-visits/<uuid:visit_id>/",
        views.visit_detail,
        name="detail",
    ),
]
