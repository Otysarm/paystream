"""Walk through the whole API and print each step - ideal for screenshots / screen recordings.
Usage:  python scripts/demo.py [base_url]      (default http://localhost:8000)
Needs only the Python standard library."""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
RUN = str(int(time.time()))[-6:]


def call(method, path, body=None, token=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return r.status, (data if raw else json.loads(data))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def step(title, method, path, body=None, token=None):
    status, data = call(method, path, body, token)
    print(f"\n=== {title}\n{method} {path}  ->  HTTP {status}")
    shown = json.dumps(data, indent=2)
    import re
    shown = re.sub(r'"(eyJ[\w-]{20})[\w.-]+"', r'"\1..."', shown)  # shorten JWTs for readability
    print(shown[:1200])
    return data


alice, bob = f"alice{RUN}", f"bob{RUN}"
a = step("1. Register Alice", "POST", "/api/v1/auth/register",
         {"username": alice, "email": f"{alice}@example.com", "password": "S3cure-pass-99"})["access"]
b = step("2. Register Bob", "POST", "/api/v1/auth/register",
         {"username": bob, "email": f"{bob}@example.com", "password": "S3cure-pass-99"})["access"]
step("3. Alice tops up $200 by card", "POST", "/api/v1/payments/process",
     {"amount": "200.00", "method": "card", "kind": "topup", "payment_method": "pm_card_visa"}, a)
pay = step("4. Alice pays $49.99 from her wallet", "POST", "/api/v1/payments/process",
           {"amount": "49.99", "method": "wallet", "description": "Pro plan - monthly",
            "idempotency_key": f"order-{RUN}"}, a)
step("5. Same request again (idempotent - no double charge)", "POST", "/api/v1/payments/process",
     {"amount": "49.99", "method": "wallet", "description": "Pro plan - monthly",
      "idempotency_key": f"order-{RUN}"}, a)
step("6. Alice sends Bob $25", "POST", "/api/v1/wallets/transfer", {"recipient_username": bob, "amount": "25.00"}, a)
step("7. Alice tries to overspend ($9999)", "POST", "/api/v1/payments/process",
     {"amount": "9999", "method": "wallet"}, a)
step("8. Alice's balance", "GET", "/api/v1/wallets/balance", token=a)
step("9. Bob's balance", "GET", "/api/v1/wallets/balance", token=b)
step("10. Alice's ledger (debits only)", "GET", "/api/v1/wallets/transactions?type=debit", token=a)
step("11. Alice's invoices", "GET", "/api/v1/invoices/", token=a)
st, pdf = call("GET", f"/api/v1/invoices/{pay['invoice_id']}/pdf", token=a, raw=True)
open("demo_invoice.pdf", "wb").write(pdf)
print(f"\n=== 12. Invoice PDF downloaded -> demo_invoice.pdf ({len(pdf)} bytes, HTTP {st})")
