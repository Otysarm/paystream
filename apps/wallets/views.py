from django.contrib.auth import get_user_model
from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .filters import TransactionFilter
from .serializers import TransactionSerializer, TransferSerializer, WalletSerializer

User = get_user_model()


class BalanceView(APIView):
    """Current wallet balance (cached in Redis for a few seconds, invalidated on every change)."""

    @extend_schema(responses=WalletSerializer)
    def get(self, request):
        key = services.balance_cache_key(request.user.pk)
        data = cache.get(key)
        if data is None:
            data = WalletSerializer(request.user.wallet).data
            data = {**data, "balance": str(data["balance"]), "updated_at": str(data["updated_at"])}
            cache.set(key, data, services.BALANCE_CACHE_TTL)
        return Response(data)


class TransferView(APIView):
    """Send money to another PayStream user by username."""
    throttle_scope = "payments"

    @extend_schema(request=TransferSerializer, responses={201: TransactionSerializer})
    def post(self, request):
        ser = TransferSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        recipient = User.objects.filter(username=d["recipient_username"]).select_related("wallet").first()
        if recipient is None:
            return Response({"recipient_username": ["Unknown user."]}, status=status.HTTP_404_NOT_FOUND)
        if recipient.pk == request.user.pk:
            return Response({"recipient_username": ["You cannot transfer to yourself."]}, status=400)
        try:
            tx = services.transfer(request.user.wallet.pk, recipient.wallet.pk, d["amount"], d["description"])
        except services.InsufficientFunds:
            return Response({"detail": "Insufficient wallet balance."}, status=status.HTTP_402_PAYMENT_REQUIRED)
        return Response(TransactionSerializer(tx).data, status=status.HTTP_201_CREATED)


class TransactionListView(generics.ListAPIView):
    """Paginated ledger. Filter by type, category, min_amount, max_amount, date_from, date_to; order with ?ordering=."""
    serializer_class = TransactionSerializer
    filterset_class = TransactionFilter
    ordering_fields = ["created_at", "amount"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return services.Transaction.objects.none()
        return self.request.user.wallet.transactions.select_related("counterparty__user")
