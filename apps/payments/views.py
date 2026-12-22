import json
import logging

import stripe
from django.conf import settings
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .filters import PaymentFilter
from .models import Payment, WebhookEvent
from .serializers import PaymentRequestSerializer, PaymentSerializer

log = logging.getLogger(__name__)


class ProcessPaymentView(APIView):
    """Process a payment from the wallet or by card (Stripe). Returns 402 if it was declined."""
    throttle_scope = "payments"

    @extend_schema(request=PaymentRequestSerializer, responses={201: PaymentSerializer, 402: PaymentSerializer})
    def post(self, request):
        ser = PaymentRequestSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        try:
            payment, created = services.process_payment(request.user, ser.validated_data)
        except IntegrityError:  # concurrent request with the same idempotency key
            payment = Payment.objects.get(user=request.user, idempotency_key=ser.validated_data["idempotency_key"])
            created = False
        if payment.status == Payment.Status.FAILED:
            code = status.HTTP_402_PAYMENT_REQUIRED
        else:
            code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentSerializer(payment).data, status=code)


class PaymentHistoryView(generics.ListAPIView):
    """Your payments. Filter by status, method, kind, currency, date_from, date_to."""
    serializer_class = PaymentSerializer
    filterset_class = PaymentFilter
    ordering_fields = ["created_at", "amount"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        return Payment.objects.filter(user=self.request.user).select_related("invoice")


class PaymentDetailView(generics.RetrieveAPIView):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        return Payment.objects.filter(user=self.request.user).select_related("invoice")


class StripeWebhookView(APIView):
    """Stripe event receiver. Verifies the signature, de-duplicates events and updates payments."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(request=None, responses={200: OpenApiResponse(description="Event accepted")})
    def post(self, request):
        payload = request.body
        secret = settings.STRIPE_WEBHOOK_SECRET
        try:
            if secret:
                event = stripe.Webhook.construct_event(
                    payload, request.META.get("HTTP_STRIPE_SIGNATURE", ""), secret)
                event = json.loads(payload)  # plain dict is easier to work with
            elif settings.ALLOW_UNSIGNED_WEBHOOKS:
                event = json.loads(payload)
            else:
                return Response({"detail": "Webhook secret not configured."}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, stripe.SignatureVerificationError):
            return Response({"detail": "Invalid payload or signature."}, status=status.HTTP_400_BAD_REQUEST)

        event_id, event_type = event.get("id", ""), event.get("type", "")
        _, is_new = WebhookEvent.objects.get_or_create(
            stripe_event_id=event_id, defaults={"type": event_type, "payload": event})
        if not is_new:
            return Response({"received": True, "duplicate": True})

        obj = event.get("data", {}).get("object", {})
        payment = Payment.objects.filter(stripe_payment_intent_id=obj.get("id", "")).first()
        if payment is None and obj.get("metadata", {}).get("payment_id"):
            payment = Payment.objects.filter(pk=obj["metadata"]["payment_id"]).first()

        if payment and event_type == "payment_intent.succeeded":
            services.mark_succeeded(payment.pk)
        elif payment and event_type == "payment_intent.payment_failed":
            reason = (obj.get("last_payment_error") or {}).get("message", "Payment failed.")
            services.mark_failed(payment.pk, reason)
        else:
            log.info("Ignoring Stripe event %s (%s)", event_id, event_type)
        return Response({"received": True})
