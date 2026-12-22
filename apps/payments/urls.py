from django.urls import path

from .views import PaymentDetailView, PaymentHistoryView, ProcessPaymentView, StripeWebhookView

urlpatterns = [
    path("process", ProcessPaymentView.as_view(), name="payment-process"),
    path("history", PaymentHistoryView.as_view(), name="payment-history"),
    path("webhook/stripe", StripeWebhookView.as_view(), name="stripe-webhook"),
    path("<uuid:pk>", PaymentDetailView.as_view(), name="payment-detail"),
]
