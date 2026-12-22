import uuid

from django.conf import settings
from django.db import models


class Payment(models.Model):
    class Method(models.TextChoices):
        WALLET = "wallet", "Wallet"
        CARD = "card", "Card (Stripe)"

    class Kind(models.TextChoices):
        CHARGE = "charge", "Charge"      # pay for something
        TOPUP = "topup", "Wallet top-up"  # card -> wallet

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    method = models.CharField(max_length=10, choices=Method.choices)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CHARGE)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    description = models.CharField(max_length=255, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    stripe_payment_intent_id = models.CharField(max_length=80, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "idempotency_key"], condition=~models.Q(idempotency_key=""),
                name="unique_idempotency_key_per_user",
            ),
        ]

    def __str__(self):
        return f"{self.id} {self.amount} {self.currency} [{self.status}]"


class WebhookEvent(models.Model):
    """Every Stripe event we have handled - guarantees each is processed at most once."""
    stripe_event_id = models.CharField(max_length=80, unique=True)
    type = models.CharField(max_length=80)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.type} {self.stripe_event_id}"
