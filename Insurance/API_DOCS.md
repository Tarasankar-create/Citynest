# Insurance Module — API Documentation

**Base URL:** `/api/insurance/`  
**Auth:** Most read endpoints are public. Admin write endpoints require `role=ADMIN`. Quote submission is public (anonymous or authenticated).

---

## Table of Contents

1. [Provider Endpoints (Admin)](#1-provider-endpoints-admin)
2. [Provider Endpoints (Public)](#2-provider-endpoints-public)
3. [Quote Request Endpoints](#3-quote-request-endpoints)
4. [Callback Request Endpoint](#4-callback-request-endpoint)
5. [Signals & Notifications Reference](#5-signals--notifications-reference)
6. [Filtering & Sorting Reference](#6-filtering--sorting-reference)
7. [Field Schema Reference](#7-field-schema-reference)

---

## 1. Provider Endpoints (Admin)

### `GET /api/insurance/admin/providers/`
List all insurance providers (active and inactive).

**Query Params:**

| Param | Type | Example | Description |
|---|---|---|---|
| `search` | string | `HDFC` | Searches `name`, `short_name`, `type`, `headquarters` |
| `type` | string | `Home Insurance` | Filter by exact insurance type |
| `verified` | bool | `true` | Filter by verification status |
| `featured` | bool | `true` | Filter by featured flag |
| `is_active` | bool | `false` | Include deactivated providers |

**Response `200`:**
```json
[
  {
    "id": 1,
    "name": "HDFC ERGO General Insurance",
    "shortName": "HDFC ERGO",
    "slug": "hdfc-ergo",
    "type": "Home Insurance",
    "subTypes": ["Home Insurance", "Fire Insurance", "Flood Cover"],
    "established": 2002,
    "headquarters": "Mumbai, Maharashtra",
    "claimSettlementRatio": "96.30",
    "premiumMin": "2500.00",
    "premiumMax": "25000.00",
    "coverageMin": "1000000.00",
    "coverageMax": "50000000.00",
    "about": "...",
    "longAbout": "...",
    "verified": true,
    "featured": true,
    "isActive": true,
    "rating": "4.80",
    "phone": "1800-2700-700",
    "email": "homeinsurance@hdfcergo.com",
    "website": "https://www.hdfcergo.com",
    "highlights": ["96.3% Claim Settlement Ratio", "24×7 Claims Support"],
    "plans": [...],
    "coverageTypes": ["Fire & Allied Perils", "Earthquake", "Flood & Cyclone"],
    "exclusions": ["Wilful Damage", "Wear & Tear"],
    "awards": ["Best Home Insurance Provider — BFSI Awards 2023"],
    "createdAt": "2026-09-21T12:00:00Z",
    "updatedAt": "2026-09-21T12:00:00Z"
  }
]
```

---

### `POST /api/insurance/admin/providers/`
Onboard a new insurance provider. Accepts camelCase or snake_case fields.

**Request Body:** (camelCase — same as frontend JSON)
```json
{
  "name": "HDFC ERGO General Insurance",
  "shortName": "HDFC ERGO",
  "type": "Home Insurance",
  "subTypes": ["Home Insurance", "Fire Insurance", "Flood Cover"],
  "established": 2002,
  "headquarters": "Mumbai, Maharashtra",
  "claimSettlementRatio": 96.3,
  "premiumMin": 2500,
  "premiumMax": 25000,
  "coverageMin": 1000000,
  "coverageMax": 50000000,
  "about": "One of India's leading private general insurers...",
  "longAbout": "HDFC ERGO General Insurance is a joint venture...",
  "verified": true,
  "featured": true,
  "phone": "1800-2700-700",
  "email": "homeinsurance@hdfcergo.com",
  "website": "https://www.hdfcergo.com",
  "highlights": ["96.3% Claim Settlement Ratio"],
  "plans": [
    {
      "name": "Home Shield Basic",
      "coverageAmount": "₹10–50 Lakhs",
      "annualPremium": "₹2,500–₹5,000",
      "keyFeatures": ["Structure Cover", "Fire & Allied Perils"]
    }
  ],
  "coverageTypes": ["Fire & Allied Perils", "Earthquake"],
  "exclusions": ["Wilful Damage", "Wear & Tear"],
  "awards": ["Best Home Insurance Provider — BFSI Awards 2023"]
}
```

**Response `201`:**
```json
{
  "message": "Insurance provider 'HDFC ERGO General Insurance' onboarded successfully.",
  "provider": { ... }
}
```

---

### `GET /api/insurance/admin/providers/<id>/`
Retrieve a single provider by primary key.

**Response `200`:** Full provider object (same schema as list above).  
**Response `404`:** `{ "detail": "Insurance provider not found." }`

---

### `PUT /api/insurance/admin/providers/<id>/`
Full update of a provider. All required fields must be provided.

### `PATCH /api/insurance/admin/providers/<id>/`
Partial update — only send fields that need to change.

**Response `200`:**
```json
{
  "message": "Insurance provider 'HDFC ERGO General Insurance' updated successfully.",
  "provider": { ... }
}
```

---

### `DELETE /api/insurance/admin/providers/<id>/`
Permanently deletes the provider record.

**Response `200`:**
```json
{
  "message": "Insurance provider 'HDFC ERGO General Insurance' has been deleted successfully."
}
```

---

### `POST /api/insurance/admin/providers/<id>/toggle-active/`
Quickly onboard / unboard (activate / deactivate) a provider. If `"is_active"` is passed in the body, sets that boolean state; otherwise inverts current status.

**Request Body (optional):**
```json
{
  "is_active": false
}
```

**Response `200`:**
```json
{
  "message": "Insurance provider 'HDFC ERGO General Insurance' unboarded and deactivated successfully.",
  "is_active": false,
  "provider": { ... }
}
```

---

## 2. Provider Endpoints (Public & Buyer)

### `GET /api/insurance/` & `GET /api/insurance/providers/`
Public directory of **active** insurance providers for comparison pages, buyer portal, and owner services. Both URLs return the same dynamic catalog.

**Query Params:**

| Param | Type | Example | Description |
|---|---|---|---|
| `search` | string | `ICICI` | Searches `name`, `short_name`, `type` |
| `type` | string | `Home Insurance` | Filter by type (case-insensitive) |
| `featured` | bool | `true` | Show only featured providers |
| `sort` | string | `csr` | Sort order (see [Filtering Reference](#6-filtering--sorting-reference)) |

**Response `200`:** Array of active provider objects.

---

### `GET /api/insurance/providers/<identifier>/`
Get a single active provider by **ID** (integer) or **slug** (string).

**Examples:**
```
GET /api/insurance/providers/1/
GET /api/insurance/providers/hdfc-ergo/
```

**Response `200`:** Single provider object.  
**Response `404`:** `{ "detail": "Insurance provider not found." }`

---

## 3. Quote Request Endpoints

### `POST /api/insurance/quotes/`
Submit a free insurance quote request. Also available at `/api/insurance/quote/`.

**Auth:** Optional — anonymous or logged-in users.

**Request Body:**
```json
{
  "provider": 1,
  "clientName": "Rahul Sharma",
  "clientMobile": "9876543210",
  "clientEmail": "rahul@example.com",
  "propertyType": "Apartment",
  "propertyAge": "5 years",
  "coverageAmount": "₹25 Lakhs",
  "planName": "Home Shield Basic",
  "description": "Looking for comprehensive home cover."
}
```

> **Aliases:** `name` → `clientName`, `phone` → `clientMobile`, `email` → `clientEmail` are also accepted for frontend convenience.

**Response `201`:**
```json
{
  "message": "Insurance quote request submitted successfully for HDFC ERGO General Insurance.",
  "quote": {
    "id": 1,
    "quoteId": "INS210926001",
    "provider": 1,
    "clientName": "Rahul Sharma",
    "clientMobile": "9876543210",
    "clientEmail": "rahul@example.com",
    "propertyType": "Apartment",
    "planName": "Home Shield Basic",
    "requestType": "FREE_QUOTE",
    "status": "NEW",
    "createdAt": "2026-09-21T12:00:00Z"
  }
}
```

---

### `GET /api/insurance/quotes/`
List quote requests. Also accessible at `/api/buyer/insurance/quotes/` and `/api/buyer/insurance-quotes/`.

**Auth required.**

- **Admin role** → returns all quote requests across all users.
- **Buyer / Regular user** → returns only their own submissions.

**Response `200`:** Array of quote objects.  
**Response `401`:** `{ "detail": "Authentication required to view requests." }`

---

### `GET /api/buyer/dashboard/`
Consolidated Buyer Dashboard BFF overview endpoint. Returns user stats, active subscriptions, recent enquiries, plus:
- `insurance_quotes`: Array of up to 5 most recent quotes submitted by this buyer.
- `insurance_quotes_count`: Total number of insurance quote requests submitted by this buyer.
- `stats.insurance_quotes`: Quote count in stats block.

---

## 4. Callback Request Endpoint

### `POST /api/insurance/request-callback/`
Request a 30-minute callback from an insurance advisor. Also at `/api/insurance/callback/`.

Behaves identically to the quote endpoint but sets `requestType = CALLBACK_30MIN` automatically.

**Request Body:** Same as quote request.

**Response `201`:**
```json
{
  "message": "Callback request registered with HDFC ERGO General Insurance! An insurance advisor will call you within 30 minutes at 9876543210.",
  "callback": { ... }
}
```

---

## 5. Signals & Notifications Reference

The `Insurance` module uses **Django signals** + **Celery async tasks** with a synchronous fallback when Redis is unavailable.

### Signal Flow

```
InsuranceQuoteRequest.save()
    │
    ├─ pre_save  → stash previous status + assigned_expert_id
    │
    └─ post_save →
         ├─ created=True, FREE_QUOTE      → event: "created"
         ├─ created=True, CALLBACK_30MIN  → event: "callback_created"
         ├─ created=False, status changed → event: "status_updated"
         └─ created=False, expert changed → event: "expert_assigned"
```

### Notification Events

| Event | Recipients | Channel |
|---|---|---|
| `created` | All Admin users + Client (if registered) | FCM Push + Webhook |
| `callback_created` | All Admin users + Client (if registered) | FCM Push + Webhook |
| `status_updated` | Client (registered user only) | FCM Push + Webhook |
| `expert_assigned` | Assigned expert user | FCM Push + Webhook |

### Files

| File | Purpose |
|---|---|
| `signals.py` | Hooks into `pre_save` / `post_save` on `InsuranceQuoteRequest` |
| `tasks.py` | Celery task `send_insurance_notification_task` with 3 retries |
| `notifications/service.py` | `dispatch_insurance_notifications(pk, event)` — main dispatcher |
| `notifications/payloads.py` | Builds structured message dicts per event type |
| `apps.py` | `ready()` registers signals on Django startup |

---

## 6. Filtering & Sorting Reference

### `sort` values for public provider listing

| Value | Sorts By |
|---|---|
| `csr` / `claim_ratio` / `claimsettlementratio` | Claim Settlement Ratio ↓ |
| `premium_asc` / `price_asc` | Minimum premium ↑ |
| `premium_desc` / `price_desc` | Minimum premium ↓ |
| `coverage` / `coverage_desc` | Maximum coverage ↓ |
| _(default)_ | Featured first, then CSR ↓, then name ↑ |

---

## 7. Field Schema Reference

### InsuranceProvider

| API Field (camelCase) | DB Field (snake_case) | Type | Required |
|---|---|---|---|
| `id` | `id` | int | auto |
| `name` | `name` | string | ✅ |
| `shortName` | `short_name` | string | — |
| `slug` | `slug` | string | auto |
| `type` | `type` | string | — |
| `subTypes` | `sub_types` | JSON array | — |
| `established` | `established` | int | — |
| `headquarters` | `headquarters` | string | — |
| `claimSettlementRatio` | `claim_settlement_ratio` | decimal | — |
| `premiumMin` | `premium_min` | decimal | — |
| `premiumMax` | `premium_max` | decimal | — |
| `coverageMin` | `coverage_min` | decimal | — |
| `coverageMax` | `coverage_max` | decimal | — |
| `about` | `about` | text | — |
| `longAbout` | `long_about` | text | — |
| `verified` | `verified` | bool | — |
| `featured` | `featured` | bool | — |
| `isActive` | `is_active` | bool | — |
| `rating` | `rating` | decimal | — |
| `phone` | `phone` | string | — |
| `email` | `email` | email | — |
| `website` | `website` | url | — |
| `highlights` | `highlights` | JSON array | — |
| `plans` | `plans` | JSON array | — |
| `coverageTypes` | `coverage_types` | JSON array | — |
| `exclusions` | `exclusions` | JSON array | — |
| `awards` | `awards` | JSON array | — |
| `createdAt` | `created_at` | datetime | auto |
| `updatedAt` | `updated_at` | datetime | auto |

### InsuranceQuoteRequest

| API Field (camelCase) | DB Field (snake_case) | Type | Required |
|---|---|---|---|
| `id` | `id` | int | auto |
| `quoteId` | `quote_id` | string | auto |
| `provider` | `provider` | FK (int) | — |
| `clientName` | `client_name` | string | ✅ |
| `clientMobile` | `client_mobile` | string | ✅ |
| `clientEmail` | `client_email` | email | — |
| `propertyType` | `property_type` | string | — |
| `propertyAge` | `property_age` | string | — |
| `coverageAmount` | `coverage_amount` | string | — |
| `planName` | `plan_name` | string | — |
| `requestType` | `request_type` | `FREE_QUOTE` / `CALLBACK_30MIN` | — |
| `status` | `status` | `NEW` / `CONTACTED` / `QUOTED` / `POLICY_ISSUED` / `CLOSED` | auto |
| `description` | `description` | text | — |
| `assignedExpert` | `assigned_expert` | FK (int) | — |
| `notes` | `notes` | text | — |
| `createdAt` | `created_at` | datetime | auto |
| `updatedAt` | `updated_at` | datetime | auto |
