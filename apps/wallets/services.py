"""All balance changes go through here: row-locked, atomic, ledgered."""
from decimal import Decimal

from django.core.cache import cache
from django.db import transaction

from .models import Transaction, Wallet

BALANCE_CACHE_TTL = 30


class InsufficientFunds(Exception):
    pass


def balance_cache_key(user_id):
    return f"wallet:balance:{user_id}"


def _invalidate(*user_ids):
    keys = [balance_cache_key(u) for u in user_ids]
    cache.delete_many(keys)  # now...
    transaction.on_commit(lambda: cache.delete_many(keys))  # ...and again once committed (no stale re-fill)


def _apply(wallet, tx_type, category, amount, description="", reference="", counterparty=None):
    """Mutate an already-locked wallet and write the ledger row."""
    amount = Decimal(amount)
    if tx_type == Transaction.Type.DEBIT:
        if wallet.balance < amount:
            raise InsufficientFunds("Insufficient wallet balance.")
        wallet.balance -= amount
    else:
        wallet.balance += amount
    wallet.save(update_fields=["balance", "updated_at"])
    _invalidate(wallet.user_id)
    return Transaction.objects.create(
        wallet=wallet, type=tx_type, category=category, amount=amount, balance_after=wallet.balance,
        description=description, reference=reference, counterparty=counterparty,
    )


@transaction.atomic
def credit(wallet_id, amount, category=Transaction.Category.TOPUP, description="", reference=""):
    wallet = Wallet.objects.select_for_update().select_related("user").get(pk=wallet_id)
    return _apply(wallet, Transaction.Type.CREDIT, category, amount, description, reference)


@transaction.atomic
def debit(wallet_id, amount, category=Transaction.Category.PAYMENT, description="", reference=""):
    wallet = Wallet.objects.select_for_update().select_related("user").get(pk=wallet_id)
    return _apply(wallet, Transaction.Type.DEBIT, category, amount, description, reference)


@transaction.atomic
def transfer(sender_wallet_id, recipient_wallet_id, amount, description=""):
    """Move money between two wallets. Rows are locked in pk order to avoid deadlocks."""
    wallets = {
        w.pk: w for w in
        Wallet.objects.select_for_update().select_related("user")
        .filter(pk__in=[sender_wallet_id, recipient_wallet_id]).order_by("pk")
    }
    sender, recipient = wallets[sender_wallet_id], wallets[recipient_wallet_id]
    out = _apply(sender, Transaction.Type.DEBIT, Transaction.Category.TRANSFER_OUT, amount,
                 description or f"Transfer to {recipient.user.username}", counterparty=recipient)
    _apply(recipient, Transaction.Type.CREDIT, Transaction.Category.TRANSFER_IN, amount,
           description or f"Transfer from {sender.user.username}", counterparty=sender)
    return out
