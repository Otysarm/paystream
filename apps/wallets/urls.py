from django.urls import path

from .views import BalanceView, TransactionListView, TransferView

urlpatterns = [
    path("balance", BalanceView.as_view(), name="wallet-balance"),
    path("transfer", TransferView.as_view(), name="wallet-transfer"),
    path("transactions", TransactionListView.as_view(), name="wallet-transactions"),
]
