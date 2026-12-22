import json
from decimal import Decimal

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.payments.models import Payment


class Base(APITestCase):
    def setUp(self):
        cache.clear()

    def register(self, name="alice"):
        r = self.client.post("/api/v1/auth/register", {
            "username": name, "email": f"{name}@example.com", "password": "S3cure-pass-99"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.data["access"]

    def auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def topup(self, amount="100.00"):
        r = self.client.post("/api/v1/payments/process", {
            "amount": amount, "method": "card", "kind": "topup"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r


class AuthTests(Base):
    def test_register_login_me(self):
        self.register()
        r = self.client.post("/api/v1/auth/login", {"username": "alice", "password": "S3cure-pass-99"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.auth(r.data["access"])
        self.assertEqual(self.client.get("/api/v1/auth/me").data["username"], "alice")

    def test_endpoints_require_jwt(self):
        self.assertEqual(self.client.get("/api/v1/wallets/balance").status_code, 401)

    def test_duplicate_email_rejected(self):
        self.register()
        r = self.client.post("/api/v1/auth/register", {
            "username": "bob", "email": "ALICE@example.com", "password": "S3cure-pass-99"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_login_rate_limit(self):
        codes = [self.client.post("/api/v1/auth/login", {"username": "x", "password": "y"}, format="json").status_code
                 for _ in range(12)]
        self.assertEqual(codes[-1], 429)


class MoneyTests(Base):
    def test_topup_pay_invoice_flow(self):
        self.auth(self.register())
        self.topup("100.00")
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("100.00"))

        r = self.client.post("/api/v1/payments/process", {
            "amount": "30.50", "method": "wallet", "description": "Coffee subscription"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], "succeeded")
        self.assertIsNotNone(r.data["invoice_id"])
        # balance cache must be invalidated after the debit
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("69.50"))

        pdf = self.client.get(f"/api/v1/invoices/{r.data['invoice_id']}/pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get("/api/v1/invoices/").data["count"], 2)  # top-up + charge

        tx = self.client.get("/api/v1/wallets/transactions?type=debit")
        self.assertEqual(tx.data["count"], 1)
        self.assertEqual(self.client.get("/api/v1/wallets/transactions?min_amount=50").data["count"], 1)

    def test_insufficient_funds(self):
        self.auth(self.register())
        r = self.client.post("/api/v1/payments/process", {"amount": "5", "method": "wallet"}, format="json")
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.data["status"], "failed")

    def test_idempotency_key(self):
        self.auth(self.register())
        body = {"amount": "10", "method": "card", "kind": "topup", "idempotency_key": "abc"}
        a = self.client.post("/api/v1/payments/process", body, format="json")
        b = self.client.post("/api/v1/payments/process", body, format="json")
        self.assertEqual((a.status_code, b.status_code), (201, 200))
        self.assertEqual(a.data["id"], b.data["id"])
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("10.00"))

    def test_transfer(self):
        self.auth(self.register("alice"))
        self.topup("50")
        bob = self.register("bob")
        self.auth(self.register("carol"))  # switch away, then back to alice
        r = self.client.post("/api/v1/auth/login", {"username": "alice", "password": "S3cure-pass-99"}, format="json")
        self.auth(r.data["access"])
        t = self.client.post("/api/v1/wallets/transfer", {"recipient_username": "bob", "amount": "20"}, format="json")
        self.assertEqual(t.status_code, 201)
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("30.00"))
        self.auth(bob)
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("20.00"))
        self.auth(r.data["access"])
        over = self.client.post("/api/v1/wallets/transfer", {"recipient_username": "bob", "amount": "999"}, format="json")
        self.assertEqual(over.status_code, 402)

    def test_users_cannot_see_each_others_data(self):
        self.auth(self.register("alice"))
        pid = self.topup("10").data["id"]
        self.auth(self.register("mallory"))
        self.assertEqual(self.client.get(f"/api/v1/payments/{pid}").status_code, 404)


class WebhookTests(Base):
    def event(self, kind, payment, eid="evt_1"):
        return json.dumps({"id": eid, "type": kind, "data": {"object": {
            "id": payment.stripe_payment_intent_id, "metadata": {"payment_id": str(payment.id)},
            "last_payment_error": {"message": "Card declined"}}}})

    def make_pending(self):
        self.auth(self.register())
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.get(username="alice")
        return Payment.objects.create(user=user, amount=Decimal("25"), currency="USD", method="card",
                                      kind="topup", stripe_payment_intent_id="pi_123")

    @override_settings(ALLOW_UNSIGNED_WEBHOOKS=True)
    def test_succeeded_is_applied_once(self):
        p = self.make_pending()
        for _ in range(2):  # Stripe retries - second delivery must be a no-op
            r = self.client.post("/api/v1/payments/webhook/stripe", self.event("payment_intent.succeeded", p),
                                 content_type="application/json")
            self.assertEqual(r.status_code, 200)
        p.refresh_from_db()
        self.assertEqual(p.status, "succeeded")
        self.assertEqual(Decimal(self.client.get("/api/v1/wallets/balance").data["balance"]), Decimal("25.00"))

    @override_settings(ALLOW_UNSIGNED_WEBHOOKS=True)
    def test_failed(self):
        p = self.make_pending()
        self.client.post("/api/v1/payments/webhook/stripe", self.event("payment_intent.payment_failed", p),
                         content_type="application/json")
        p.refresh_from_db()
        self.assertEqual((p.status, p.failure_reason), ("failed", "Card declined"))

    @override_settings(ALLOW_UNSIGNED_WEBHOOKS=False, STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_bad_signature_rejected(self):
        p = self.make_pending()
        r = self.client.post("/api/v1/payments/webhook/stripe", self.event("payment_intent.succeeded", p),
                             content_type="application/json", HTTP_STRIPE_SIGNATURE="t=1,v1=bad")
        self.assertEqual(r.status_code, 400)


class DocsTests(Base):
    def test_swagger_and_schema(self):
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        r = self.client.get("/api/schema/?format=json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("/api/v1/payments/process", json.loads(r.content)["paths"])
