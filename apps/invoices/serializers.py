from rest_framework import serializers

from .models import Invoice


class InvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = ("id", "number", "payment", "amount", "currency", "description", "status", "issued_at")
        read_only_fields = fields
