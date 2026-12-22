from decimal import Decimal

from rest_framework import serializers

from .models import Transaction, Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ("balance", "currency", "updated_at")
        read_only_fields = fields


class TransactionSerializer(serializers.ModelSerializer):
    counterparty_username = serializers.CharField(source="counterparty.user.username", read_only=True, default=None)

    class Meta:
        model = Transaction
        fields = ("id", "type", "category", "amount", "balance_after", "description",
                  "reference", "counterparty_username", "created_at")
        read_only_fields = fields


class TransferSerializer(serializers.Serializer):
    recipient_username = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
