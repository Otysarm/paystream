from decimal import Decimal

import stripe
from django.conf import settings
from django.db import transaction

from apps.invoices.services import create_invoice_for_payment
from apps.wallets import services as wallet_services
from apps.wallets.models import Transaction

from .models import Payment


def stripe_enabled():
    return bool(settings.STRIPE_SECRET_KEY)


def _cents(amount: Decimal) -> int:
    return int((Decimal(amount) * 100).to_integral_value())


@transaction.atomic
def mark_succeeded(payment_id):
    """Idempotent. Credits the wallet for top-ups and issues the invoice."""
    payment = Payment.objects.select_for_update().select_related("user__wallet").get(pk=payment_id)
    if payment.status == Payment.Status.SUCCEEDED:
        return payment
    payment.status = Payment.Status.SUCCEEDED
    payment.failure_reason = ""
    payment.save(update_fields=["status", "failure_reason", "updated_at"])
    if payment.kind == Payment.Kind.TOPUP:
        wallet_services.credit(
            payment.user.wallet.pk, payment.amount, Transaction.Category.TOPUP,
            description=payment.description or "Card top-up", reference=str(payment.id),
        )
    create_invoice_for_payment(payment)
    return payment


def mark_failed(payment_id, reason=""):
    Payment.objects.filter(pk=payment_id, status=Payment.Status.PENDING).update(
        status=Payment.Status.FAILED, failure_reason=reason[:255],
    )
    return Payment.objects.get(pk=payment_id)


def process_payment(user, data):
    """Create and run a payment. Returns (payment, created)."""
    key = data.get("idempotency_key", "")
    if key:
        existing = Payment.objects.filter(user=user, idempotency_key=key).first()
        if existing:
            return existing, False

    payment = Payment.objects.create(
        user=user, amount=data["amount"], currency=data["currency"], method=data["method"],
        kind=data["kind"], description=data.get("description", ""), idempotency_key=key,
    )

    if payment.method == Payment.Method.WALLET:
        try:
            with transaction.atomic():
                wallet_services.debit(
                    user.wallet.pk, payment.amount, Transaction.Category.PAYMENT,
                    description=payment.description or "Payment", reference=str(payment.id),
                )
                mark_succeeded(payment.pk)
        except wallet_services.InsufficientFunds:
            mark_failed(payment.pk, "Insufficient wallet balance.")
        payment.refresh_from_db()
        return payment, True

    # --- card payment -------------------------------------------------------------
    if not stripe_enabled():  # MOCK mode: no Stripe keys configured, so approve instantly
        mark_succeeded(payment.pk)
        payment.refresh_from_db()
        return payment, True

    stripe.api_key = settings.STRIPE_SECRET_KEY
    params = dict(
        amount=_cents(payment.amount), currency=payment.currency.lower(),
        description=payment.description or None,
        metadata={"payment_id": str(payment.id), "user_id": str(user.pk), "kind": payment.kind},
        automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
    )
    if data.get("payment_method"):
        params.update(payment_method=data["payment_method"], confirm=True)
    try:
        intent = stripe.PaymentIntent.create(**params, idempotency_key=str(payment.id))
    except stripe.StripeError as exc:
        mark_failed(payment.pk, getattr(exc, "user_message", None) or str(exc))
        payment.refresh_from_db()
        return payment, True

    payment.stripe_payment_intent_id = intent.id
    payment.save(update_fields=["stripe_payment_intent_id", "updated_at"])
    if intent.status == "succeeded":
        mark_succeeded(payment.pk)
    payment.refresh_from_db()
    payment.client_secret = intent.client_secret  # lets a front-end confirm the intent
    return payment, True
