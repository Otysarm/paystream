from django.urls import path

from .views import InvoiceDetailView, InvoiceListView, InvoicePDFView

urlpatterns = [
    path("", InvoiceListView.as_view(), name="invoice-list"),
    path("<uuid:pk>", InvoiceDetailView.as_view(), name="invoice-detail"),
    path("<uuid:pk>/pdf", InvoicePDFView.as_view(), name="invoice-pdf"),
]
