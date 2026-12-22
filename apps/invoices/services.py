import io
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .models import Invoice


def create_invoice_for_payment(payment):
    """Idempotent: one invoice per payment. Number looks like INV-202611-3F9A1C2B."""
    invoice, _ = Invoice.objects.get_or_create(
        payment=payment,
        defaults={
            "user": payment.user,
            "number": f"INV-{datetime.utcnow():%Y%m}-{payment.id.hex[:8].upper()}",
            "amount": payment.amount,
            "currency": payment.currency,
            "description": payment.description or f"{payment.get_kind_display()} via {payment.method}",
        },
    )
    return invoice


def render_invoice_pdf(invoice) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 24)
    c.drawString(50, h - 70, "PayStream")
    c.setFont("Helvetica", 11)
    c.drawRightString(w - 50, h - 60, f"Invoice {invoice.number}")
    c.drawRightString(w - 50, h - 76, f"Issued {invoice.issued_at:%Y-%m-%d %H:%M} UTC")
    c.line(50, h - 95, w - 50, h - 95)

    user = invoice.user
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, h - 125, "Billed to")
    c.setFont("Helvetica", 11)
    c.drawString(50, h - 142, user.get_full_name() or user.username)
    c.drawString(50, h - 158, user.email)

    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, h - 210, "Description")
    c.drawRightString(w - 50, h - 210, "Amount")
    c.line(50, h - 216, w - 50, h - 216)
    c.setFont("Helvetica", 11)
    c.drawString(50, h - 235, (invoice.description or "Payment")[:70])
    c.drawRightString(w - 50, h - 235, f"{invoice.amount:,.2f} {invoice.currency}")
    c.line(50, h - 250, w - 50, h - 250)
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(w - 50, h - 275, f"Total paid: {invoice.amount:,.2f} {invoice.currency}")
    c.setFont("Helvetica", 9)
    c.drawString(50, 50, f"Payment reference: {invoice.payment_id}")
    c.showPage()
    c.save()
    return buf.getvalue()
