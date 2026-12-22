# PayStream — RESTful Payment Processing API

Django REST Framework · PostgreSQL · Redis · JWT · Stripe webhooks · Swagger/OpenAPI · Docker · GCP

| Capability | Where |
|---|---|
| JWT auth (register / login / refresh) | `apps/accounts` |
| Wallets, ledger, transfers, balance cache | `apps/wallets` |
| Payments (wallet or Stripe card), idempotency, Stripe webhook | `apps/payments` |
| Automated invoices + PDF download | `apps/invoices` |
| Rate limiting & caching (Redis) | `config/settings.py` (`THROTTLE_*`, `CACHES`) |
| Swagger / ReDoc | `/api/docs/`, `/api/redoc/`, `/api/schema/` |

## Run it

### Option A — plain Python (fastest; SQLite + in-memory cache)
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
python manage.py migrate
python manage.py createsuperuser   # optional, for /admin/
python manage.py runserver
```

### Option B — Docker (PostgreSQL + Redis, like production)
```bash
cp .env.example .env
docker compose up --build
```

Either way: **http://localhost:8000/api/docs/** is the interactive Swagger UI.
Click **Authorize** and paste the `access` token (no "Bearer" prefix needed in Swagger UI) to try protected endpoints.

Run the tests: `python manage.py test`

## Try it with curl
```bash
# 1. Register (returns access + refresh tokens)
curl -s -X POST localhost:8000/api/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"username":"alice","email":"alice@example.com","password":"S3cure-pass-99"}'

TOKEN=...paste access token...

# 2. Top up the wallet by card (mock mode: instant)
curl -s -X POST localhost:8000/api/v1/payments/process -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"amount":"100.00","method":"card","kind":"topup"}'

# 3. Pay from the wallet (idempotency_key makes retries safe)
curl -s -X POST localhost:8000/api/v1/payments/process -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"amount":"30.50","method":"wallet","description":"Pro plan","idempotency_key":"order-1001"}'

# 4. Balance, ledger, invoices
curl -s localhost:8000/api/v1/wallets/balance -H "Authorization: Bearer $TOKEN"
curl -s "localhost:8000/api/v1/wallets/transactions?type=debit&min_amount=10" -H "Authorization: Bearer $TOKEN"
curl -s localhost:8000/api/v1/invoices/ -H "Authorization: Bearer $TOKEN"
curl -s localhost:8000/api/v1/invoices/<invoice-id>/pdf -H "Authorization: Bearer $TOKEN" -o invoice.pdf
```

## Endpoints (all under `/api/v1`, JWT required unless noted)
| Method | Path | Notes |
|---|---|---|
| POST | `/auth/register` · `/auth/login` · `/auth/refresh` | public; 10 req/min |
| GET | `/auth/me` | |
| GET | `/wallets/balance` | cached 30 s, invalidated on every change |
| POST | `/wallets/transfer` | `{recipient_username, amount}`; 402 if insufficient funds |
| GET | `/wallets/transactions` | filters: `type, category, min_amount, max_amount, date_from, date_to, ordering` |
| POST | `/payments/process` | `method`: `wallet`/`card`; `kind`: `charge`/`topup`; 402 on decline |
| GET | `/payments/history`, `/payments/<id>` | filters: `status, method, kind, currency, date_from, date_to` |
| POST | `/payments/webhook/stripe` | public; signature-verified, de-duplicated |
| GET | `/invoices/`, `/invoices/<id>`, `/invoices/<id>/pdf` | one invoice per successful payment |
| GET | `/health/` | for load balancers |

## Using real Stripe (test mode)
1. Put `STRIPE_SECRET_KEY=sk_test_...` in `.env`.
2. Install the [Stripe CLI](https://stripe.com/docs/stripe-cli) and run
   `stripe listen --forward-to localhost:8000/api/v1/payments/webhook/stripe`.
   Copy the printed `whsec_...` into `STRIPE_WEBHOOK_SECRET` and restart.
3. `POST /payments/process` with `"method":"card","payment_method":"pm_card_visa"` — Stripe confirms the
   PaymentIntent, and `payment_intent.succeeded` hits the webhook, which marks the payment paid, credits the
   wallet (for top-ups) and issues the invoice. Without `payment_method`, the response includes a `client_secret`
   for a front-end to confirm with Stripe.js.

## Design notes
- **Money safety:** `Decimal` everywhere; balance changes use `select_for_update` row locks inside `transaction.atomic`;
  a DB `CHECK` forbids negative balances; every change writes an immutable ledger row.
- **Idempotency:** client-supplied `idempotency_key` (unique per user) for payments; Stripe events are stored in
  `WebhookEvent` so retried deliveries are processed once.
- **Rate limiting:** DRF throttles keyed in Redis — per-IP for anonymous, per-user for authenticated, tighter scopes
  for `auth` and `payments`.
- **Mock mode:** with no Stripe key, card payments succeed instantly so you can develop offline.

## Deploying to GCP (Cloud Run + Cloud SQL + Memorystore)
```bash
PROJECT=my-project REGION=us-central1
gcloud services enable run.googleapis.com sqladmin.googleapis.com redis.googleapis.com artifactregistry.googleapis.com

# Managed Postgres + Redis
gcloud sql instances create paystream-db --database-version=POSTGRES_16 --tier=db-g1-small --region=$REGION
gcloud sql databases create paystream --instance=paystream-db
gcloud sql users create paystream --instance=paystream-db --password='<strong-password>'
gcloud redis instances create paystream-cache --size=1 --region=$REGION

# Build & deploy (Cloud Run builds the Dockerfile for you)
gcloud run deploy paystream --source . --region=$REGION --allow-unauthenticated \
  --add-cloudsql-instances=$PROJECT:$REGION:paystream-db \
  --set-env-vars=DEBUG=0,ALLOWED_HOSTS=*,POSTGRES_HOST=/cloudsql/$PROJECT:$REGION:paystream-db,POSTGRES_DB=paystream,POSTGRES_USER=paystream \
  --set-secrets=SECRET_KEY=paystream-secret-key:latest,POSTGRES_PASSWORD=paystream-db-pass:latest,STRIPE_SECRET_KEY=stripe-key:latest,STRIPE_WEBHOOK_SECRET=stripe-whsec:latest
```
Memorystore needs a VPC connector (`--vpc-connector`) and `REDIS_URL=redis://<ip>:6379/0`. Point your Stripe
dashboard webhook at `https://<service-url>/api/v1/payments/webhook/stripe`. Cloud Run logs/metrics cover monitoring
(Cloud Logging + Cloud Monitoring); `/health/` is available for uptime checks.
