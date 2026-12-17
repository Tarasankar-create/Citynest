# 💳 Payments & Transactions App — API Documentation

Welcome to the **CityNest Payments & Transactions** backend API documentation. This app serves as the centralized financial transaction ledger, Razorpay gateway integration, automated invoice generation, webhook listener, and refund processing hub for all payment flows across the platform.

---

## 📌 Base URL
`/api/payments/`

All endpoints (except the Razorpay Webhook) require JWT Bearer Authentication:
`Authorization: Bearer <access_token>`

---

## 🛠️ Endpoints Overview

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/payments/order/create/` | Authenticated | Create a Razorpay payment order and log a `PENDING` transaction |
| `POST` | `/api/payments/order/verify/` | Authenticated | Verify Razorpay HMAC-SHA256 signature, mark `SUCCESS`, auto-fulfill service, and generate invoice |
| `GET`/`POST` | `/api/payments/checkout/<order_id>/callback/` | Public | Hosted checkout callback receiver (verifies signatures & reconciles `razorpay_payment_link_id`) |
| `POST` | `/api/payments/webhook/` | Public (Razorpay) | Server-to-server webhook receiver for async payment capture, payment link paid & refund events |
| `GET` | `/api/payments/my-transactions/` | Authenticated | List all payment transactions for the authenticated user |
| `GET` | `/api/payments/transactions/<txn_id>/` | Owner / Admin | Retrieve a single transaction's details |
| `GET` | `/api/payments/invoice/<txn_id>/` | Owner / Admin | Retrieve a printable tax invoice payload |
| `GET` | `/api/payments/admin/ledger/` | `ADMIN` | Admin financial ledger with revenue aggregation and purpose/status filters |
| `POST` | `/api/payments/admin/refund/<txn_id>/` | `ADMIN` | Process full/partial refund on a successful transaction with automatic service de-fulfillment |
| `POST` | `/api/payments/admin/expire-stale/` | `ADMIN` / Cron | Background task to expire uncaptured/stale pending payment orders older than timeout window |

---

## 📖 Payment Purposes Supported

The `purpose` field supports all CityNest financial flows:
1. `SUBSCRIPTION`: User role subscription tiers (Owner Gold, Buyer Pass, Builder Pro)
2. `RENT_AGREEMENT`: E-stamping & legal validation fee for 5-step rental agreements
3. `LISTING_VERIFICATION`: Physical property inspection & agent badge verification fee
4. `BANNER_AD`: Sponsored banner advertising campaigns on homepage & search
5. `SERVICE_BOOKING`: Token / advance deposit for architects, contractors, packers, and banquet halls
6. `COMMISSION_PAYOUT`: Agent deal commission payouts and disbursements
7. `OTHER`: General value-added services

---

## 📖 Endpoint Details & Payloads

### 1. Create Payment Order
- **Endpoint:** `POST /api/payments/order/create/`
- **Request Body:**
```json
{
  "purpose": "SUBSCRIPTION",
  "reference_id": "1",
  "amount": "999.00",
  "description": "Owner Gold Monthly Subscription",
  "currency": "INR"
}
```
- **Response `201 Created`:**
```json
{
  "transaction_id": "TXN0909260001",
  "order_id": "order_OW0809260001_1788934982",
  "amount": 999.0,
  "amount_paise": 99900,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_...",
  "purpose": "SUBSCRIPTION",
  "created_at": "2026-09-09T11:52:00.000Z"
}
```

---

### 2. Verify Payment Order
- **Endpoint:** `POST /api/payments/order/verify/`
- **Request Body:**
```json
{
  "transaction_id": "TXN0909260001",
  "razorpay_order_id": "order_OW0809260001_1788934982",
  "razorpay_payment_id": "pay_O7Q8Kdfh123",
  "razorpay_signature": "e8d4a9b2c7f8a9e0..."
}
```
- **Response `200 OK`:**
```json
{
  "message": "Payment verified successfully!",
  "transaction": {
    "id": 1,
    "transaction_id": "TXN0909260001",
    "user_id": "OW0809260001",
    "user_name": "Property Owner",
    "purpose": "SUBSCRIPTION",
    "purpose_display": "Subscription Plan",
    "reference_id": "1",
    "description": "Owner Gold Monthly Subscription",
    "amount": "999.00",
    "gst_amount": "0.00",
    "total_amount": "999.00",
    "currency": "INR",
    "payment_method": "RAZORPAY",
    "status": "SUCCESS",
    "status_display": "Success / Paid",
    "gateway_order_id": "order_OW0809260001_1788934982",
    "gateway_payment_id": "pay_O7Q8Kdfh123",
    "invoice_number": "INV-202609-0001",
    "is_fulfilled": true,
    "is_refunded": false,
    "refund_amount": "0.00",
    "created_at": "2026-09-09T11:52:00.000Z"
  }
}
```

---

### 2.1 Hosted Checkout & Payment Link Callback
- **Endpoint:** `GET` / `POST /api/payments/checkout/<order_id>/callback/`
- **Access:** Public / Gateway Redirect
- **Description:** Receiver endpoint for Razorpay hosted checkout completions, direct payment link redirects, and frontend callback handlers.
- **Accepted Query / Body Parameters:**
  - `razorpay_payment_id` (string, required for success): Gateway payment confirmation ID.
  - `razorpay_order_id` (string, optional): Gateway order reference ID.
  - `razorpay_signature` (string, required for signature verification): HMAC-SHA256 signature generated by Razorpay.
  - `razorpay_payment_link_id` (string, optional): Razorpay payment link identifier (e.g. `plink_TdnRqzVrjwOHeO`).
- **Processing Logic:**
  1. If `razorpay_payment_link_id` is supplied or `order_id` begins with `plink_`, automatically calls `sync_user_payment_status(payment_link_id=...)` to reconcile user payment status and activate subscriptions.
  2. Verifies cryptographic signature using `RAZORPAY_KEY_SECRET`.
  3. Updates `PaymentTransaction` status to `SUCCESS`.
  4. Triggers `fulfill_service(txn)` to activate subscriptions, extend contact reveal credits, and clear pending link states.
  5. Returns pure JSON if requested by API / AJAX, or performs a browser 302 redirect to frontend `/dashboard?payment=success&payment_id=...` if requested via browser navigation.
- **JSON Response `200 OK`:**
```json
{
  "success": true,
  "message": "Payment verified successfully and subscription activated.",
  "payment_id": "pay_O7Q8Kdfh123",
  "order_id": "order_OW0809260001_1788934982",
  "payment_status": "PAID",
  "subscription_status": "ACTIVE"
}
```
- **Error Response `400 Bad Request`:**
```json
{
  "success": false,
  "detail": "Payment verification failed: Invalid signature."
}
```

---

### 3. Printable Tax Invoice
- **Endpoint:** `GET /api/payments/invoice/<transaction_id>/`
- **Response `200 OK`:**
```json
{
  "invoice_number": "INV-202609-0001",
  "transaction_id": "TXN0909260001",
  "date": "2026-09-09T11:52:00.000Z",
  "customer": {
    "user_id": "OW0809260001",
    "name": "Property Owner",
    "email": "owner@citynest.com",
    "mobile": "9000000002"
  },
  "seller": {
    "company_name": "CityNest Technologies Pvt. Ltd.",
    "gstin": "21AABCC1234F1Z5",
    "address": "DLF Cybercity, Patia, Bhubaneswar, Odisha 751024",
    "support_email": "support@citynest.com"
  },
  "items": [
    {
      "description": "Owner Gold Monthly Subscription",
      "purpose": "SUBSCRIPTION",
      "reference_id": "1",
      "quantity": 1,
      "unit_price": 999.0,
      "amount": 999.0
    }
  ],
  "subtotal": 999.0,
  "gst_rate": 0.0,
  "gst_amount": 0.0,
  "total": 999.0,
  "currency": "INR",
  "payment_status": "Success / Paid",
  "payment_method": "Razorpay (UPI / Card / Netbanking)",
  "gateway_payment_id": "pay_O7Q8Kdfh123"
}
```

---

### 4. Razorpay Webhook Receiver
- **Endpoint:** `POST /api/payments/webhook/`
- **Headers:** `X-Razorpay-Signature: <hmac_hex>`
- **Access:** Public (Verified via `RAZORPAY_WEBHOOK_SECRET`)
- **Supported Events & Handlers:**
  1. **`payment_link.paid` / `payment_link.partially_paid`**:
     - Extracts payment link entity ID (`payload.payment_link.entity.id`).
     - Executes `LoginAccess.services.sync_user_payment_status(payment_link_id=...)`.
     - Automatically transitions user to `payment_status="PAID"`, activates their subscription, clears `payment_link` and `payment_link_id`, unblocking all listing and posting capabilities.
  2. **`payment.captured`**:
     - Inspects `notes.payment_link_id`, `notes.link_id`, or `notes.user_id` to trigger user reconciliation.
     - Locates corresponding `PaymentTransaction` via `gateway_order_id` or `reference_id`.
     - Marks transaction `status = SUCCESS`, sets `gateway_payment_id`, and triggers `fulfill_service(txn)`.
  3. **`payment.failed`**:
     - Marks transaction `status = FAILED` and stores gateway payload.
  4. **`refund.processed` / `payment.refunded`**:
     - Marks transaction `status = REFUNDED`, logs refund event.
     - **Calendar Slot Release Safety Net**: If transaction is linked to an advertisement (`purpose="BANNER_AD"` or `REQ...`), automatically cancels the `PropertyRequest` (`status = CANCELLED`, `payment_status = "refunded"`) and deactivates any linked `BannerCampaign` (`is_active = False`), immediately freeing up reserved calendar dates.
- **Response `200 OK`:**
```json
{
  "status": "received"
}
```

---

### 5. Admin Financial Ledger & Refunds
- **Endpoint:** `GET /api/payments/admin/ledger/?purpose=SUBSCRIPTION&status=SUCCESS`
- **Access:** `ADMIN` only
- **Response `200 OK`:**
```json
{
  "total_transactions": 24,
  "total_collected_inr": 48500.0,
  "formatted_total_collected": "₹48,500.00",
  "transactions": [...]
}
```

- **Refund Endpoint:** `POST /api/payments/admin/refund/<transaction_id>/`
- **Request Body:**
```json
{
  "refund_amount": "500.00",
  "reason": "Customer cancellation within 24 hours"
}
```
- **Response `200 OK`:**
```json
{
  "message": "Refund of ₹500.00 processed successfully.",
  "transaction": {
    "transaction_id": "TXN0909260002",
    "status": "REFUNDED",
    "is_refunded": true,
    "refund_amount": "500.00",
    "refund_reason": "Customer cancellation within 24 hours"
  }
}
```

---

## ⚡ Signals & Auto-Fulfillment Architecture

The Payments app executes real-time fulfillment across the platform whenever a `PaymentTransaction` enters `status = SUCCESS`:

1. **`SUBSCRIPTION`**:
   - Resolves plan from `reference_id` or latest `PENDING_PAYMENT` subscription.
   - Creates or updates `UserSubscription` with `status = ACTIVE`, computes expiry dates (respecting `LIFETIME` billing cycles).
   - Updates `User` model: sets `plan_type = PAID`, `payment_status = PAID`, `is_active = True`, clears `payment_link` and `payment_link_id`.
   - Provisions snapshotted contact reveal credits to `ContactRevealCredit`.
2. **`RENT_AGREEMENT`**:
   - Updates `RentAgreementRequest.objects.filter(pk=txn.reference_id).update(payment_status="paid")`.
3. **`LISTING_VERIFICATION`**:
   - Updates `PropertyListing.objects.filter(listing_id=txn.reference_id).update(verification_fee_paid=True)`.
4. **`BANNER_AD`**:
   - Updates `BannerCampaign.objects.filter(pk=txn.reference_id).update(is_active=True)`.
5. **`REQ...` (Property Requests / Guaranteed Calendar Ads)**:
   - Sets `PropertyRequest.payment_status = "paid"`, `status = "approved"`, `requires_payment = False`.
   - Releases any active 15-minute checkout hold on the booked dates.
   - Invokes `auto_schedule_banner_campaign(req)`:
     - If `start_date <= today`: Immediately activates campaign (`is_active = True`).
     - If `start_date > today`: Pre-books campaign (`is_active = False`, `is_scheduled = True`) to activate automatically on `start_date`.
   - Dispatches confirmation notifications:
     - **Advertiser**: *"Payment Confirmed & Ad Scheduled! 📅"*
     - **Platform Admins**: *"Payment received for Ad Request #... Ready to be posted."*

---

## 🛑 Transaction Refund & Calendar Slot Release

Whenever a `PaymentTransaction` transitions to `status = PaymentStatus.REFUNDED` (via Admin Refund API or Razorpay Webhook):
- Django signal `on_payment_transaction_saved` detects the refund.
- If linked to an Ad Request or Banner, sets `PropertyRequest.status = PropertyRequestStatus.CANCELLED`, `payment_status = "refunded"`, and `BannerCampaign.is_active = False`.
- This releases the reserved calendar dates immediately in `BannerCalendarAvailabilityView` so other advertisers can book them without administrative intervention.

---

## 🔄 Automatic Payment Reconciliation Summary
- **Profile / Details Auto-Check**: Every time `/api/auth/profile/`, `/api/admin/users/<user_id>/`, or `/api/admin/clients/payment-details/<user_id>/` is called for a user with pending payment, the backend queries Razorpay API directly.
- **Listing & Posting Interception**: When an unpaid payment link exists, posting requests are rejected with `HTTP 402` and `code: "PAYMENT_PENDING"`. As soon as the payment link is paid, the next attempt or sync automatically unblocks the user.

