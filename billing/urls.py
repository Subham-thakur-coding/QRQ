
from django.urls import path
from . import views

app_name = "billing"

urlpatterns = [
    # Customer billing
    path("my-invoices/", views.customer_invoices, name="customer_invoices"),
    path("invoice/<int:invoice_id>/", views.invoice_detail, name="invoice_detail"),
    path("invoice/<int:invoice_id>/pdf/", views.invoice_pdf, name="invoice_pdf"),
    path(
        "invoice/<int:invoice_id>/submit-payment/",
        views.submit_payment,
        name="submit_payment",
    ),

    # Staff payment verification
    path("staff/payments/", views.staff_payments, name="staff_payments"),
    path(
        "staff/payments/<int:invoice_id>/verify/",
        views.payment_verification,
        name="payment_verification",
    ),
]
