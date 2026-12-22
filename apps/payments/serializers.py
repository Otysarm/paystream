from decimal import Decimal

from rest_framework import serializers

from .models import Payment


class PaymentRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    currency = serializers.CharField(max_length=3, default="USD")
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    kind = serializers.ChoiceField(choices=Payment.Kind.choices, default=Payment.Kind.CHARGE)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    payment_method = serializers.CharField(
        required=False, help_text="Stripe PaymentMethod id (e.g. pm_card_visa). Card payments only.")
    idempotency_key = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default="",
        help_text="Re-sending the same key returns the original payment instead of charging twice.")

    def validate_currency(self, value):
        return value.upper()

    def validate(self, attrs):
        if attrs["method"] == Payment.Method.WALLET and attrs["kind"] == Payment.Kind.TOPUP:
            raise serializers.ValidationError("A wallet cannot top itself up; use method=card.")
        wallet = self.context["request"].user.wallet
        if attrs["method"] == Payment.Method.WALLET and attrs["currency"] != wallet.currency:
            raise serializers.ValidationError(f"Wallet currency is {wallet.currency}.")
        if attrs["kind"] == Payment.Kind.TOPUP and attrs["currency"] != wallet.currency:
            raise serializers.ValidationError(f"Top-ups must be in {wallet.currency}.")
        return attrs


class PaymentSerializer(serializers.ModelSerializer):
    invoice_id = serializers.SerializerMethodField()
    client_secret = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = ("id", "amount", "currency", "method", "kind", "status", "description", "failure_reason",
                  "stripe_payment_intent_id", "client_secret", "invoice_id", "created_at")
        read_only_fields = fields

    def get_invoice_id(self, obj) -> str | None:
        inv = getattr(obj, "invoice", None)
        return str(inv.id) if inv else None

    def get_client_secret(self, obj) -> str | None:
        return getattr(obj, "client_secret", None)
