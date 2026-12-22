from django.http import HttpResponse
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics
from rest_framework.generics import get_object_or_404
from rest_framework.views import APIView

from .models import Invoice
from .serializers import InvoiceSerializer
from .services import render_invoice_pdf


class InvoiceListView(generics.ListAPIView):
    """Your invoices (one is generated automatically for every successful payment)."""
    serializer_class = InvoiceSerializer
    filterset_fields = ["status", "currency"]
    ordering_fields = ["issued_at", "amount"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Invoice.objects.none()
        return Invoice.objects.filter(user=self.request.user)


class InvoiceDetailView(generics.RetrieveAPIView):
    serializer_class = InvoiceSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Invoice.objects.none()
        return Invoice.objects.filter(user=self.request.user)


class InvoicePDFView(APIView):
    """Download the invoice as a PDF."""

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        invoice = get_object_or_404(Invoice.objects.select_related("user"), pk=pk, user=request.user)
        resp = HttpResponse(render_invoice_pdf(invoice), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{invoice.number}.pdf"'
        return resp
