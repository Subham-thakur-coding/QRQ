
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path(
        "",
        RedirectView.as_view(
            url="/accounts/login/",
            permanent=False,
        ),
        name="home",
    ),

    path("admin/", admin.site.urls),

    # Authentication
    path("accounts/", include("accounts.urls")),

    # Main application
    path("", include("core.urls")),
    path("", include("visits.urls")),
    path("", include("queues.urls")),

    # Billing and payments
    path("billing/", include("billing.urls")),

    # Private customer documents
    path("documents/", include("documents.urls")),

    # Escalations
    path("escalations/", include("escalations.urls")),

    # Analytics
    path("analytics/", include("analytics.urls")),
    # Coustomers
    path("customers/", include("customers.urls")),

    # Counter Management
    path("counters/", include("counters.urls")),

    # Department and Service Management
    path("departments/", include("departments.urls")),

    # HR Department
    path("hr/", include("hr.urls")),

    # Staff Department
    path("staff/", include("staff.urls")),

    # Staff Chat
    path("chat/", include("staff_chat.urls")),
]
