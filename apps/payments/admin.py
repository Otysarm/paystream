from django.contrib import admin

from .models import Payment, WebhookEvent


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "amount", "currency", "method", "kind", "status", "created_at")
    list_filter = ("status", "method", "kind")


admin.site.register(WebhookEvent)
