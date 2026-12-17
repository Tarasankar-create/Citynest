# Subscriptions — Pricing Plans, Payments, Quotas & Lifecycle API

Base URL: `/api/subscriptions/` (also aliased to `/api/subscription/`)

This app manages role-based subscription tiers (**Owner, Agent, Builder, Service Provider, Buyer**), Razorpay payment processing, quota limit gates (*concurrent listings, live listing duration, contact reveal wallet*), automated tier grandfathering and upgrade sync, subscription cancellation, auto-renewal, and real-time lifecycle notifications.

---

## Role-Based Access Summary

| Endpoint | Method | Guest | Buyer / Owner / Agent / Provider | Admin | Description |
|---|---|---|---|---|---|
| `/plan-types/` | `GET` | ✅ Allowed | ✅ Allowed | ✅ Allowed | List all 4 available plan types for dropdown options |
| `/plans/` | `GET` | ✅ Active only | ✅ Active only | ✅ All (with `?all=true`) | List subscription plans with role, category, and search filters |
| `/plans/` | `POST` | ❌ 401 | ❌ 403 | ✅ Admin | Create a new subscription plan (supports camelCase & snake_case) |
| `/plans/{id}/` | `GET` | ✅ Allowed | ✅ Allowed | ✅ Allowed | Retrieve detailed plan configuration |
| `/plans/{id}/` | `PATCH` / `PUT` | ❌ 401 | ❌ 403 | ✅ Admin | Update plan details (role & vertical locked if subscribers exist; auto credit top-up) |
| `/plans/{id}/` | `DELETE` | ❌ 401 | ❌ 403 | ✅ Admin | Graceful delete: auto-deactivates if subscribers exist; hard deletes if 0 subscribers |
| `/plans/{id}/toggle-status/`, `toggle/`, `status/` | `POST` / `PATCH` | ❌ 401 | ❌ 403 | ✅ Admin | Toggle `is_active` / `status` of a plan |
| `/plans/available/` (or `/available-plans/`) | `GET` | ✅ Allowed | ✅ Own role/category | ✅ Allowed | Available active plans configured by Admin (marks `is_selected: true`, `is_custom`, and discount details) |
| `/select-plan/` (or `/select/`, `/plans/select/`) | `POST` | ❌ 401 | ✅ Authenticated | ✅ Authenticated | User selects plan; creates pending subscription and dispatches notification to Admin |
| `/my/` or `/my-subscription/` | `GET` | ❌ 401 | ✅ Own active | ✅ Own active | Returns active plan, pending payment link/amount, quotas, and wallet balance |
| `/subscribe/` (or `/plans/initiate/`) | `POST` | ❌ 401 | ✅ Authenticated | ✅ Authenticated | Subscribe to plan: free plan activates immediately; paid generates Razorpay Order ID |
| `/verify-payment/` (or `/verify/`, `/plans/verify-payment/`) | `POST` | ❌ 401 | ✅ Authenticated | ✅ Authenticated | Verifies Razorpay HMAC signature, activates subscription, provisions credits, and increments redemption count |
| `/cancel/` or `/my/cancel/` | `POST` | ❌ 401 | ✅ Authenticated | ✅ Authenticated | Cancels current active subscription (`status="CANCELLED"`, `auto_renew=false`) |
| `/toggle-auto-renew/` | `POST` | ❌ 401 | ✅ Authenticated | ✅ Authenticated | Toggles or sets `auto_renew` flag on current active subscription |
| `/history/` | `GET` | ❌ 401 | ✅ Own history | ✅ Own history | View all previous subscriptions for authenticated user |
| `/admin/subscribers/` | `GET` | ❌ 401 | ❌ 403 | ✅ Admin | List all platform subscribers (supports `?search=`, `?status=`, `?role=`) |
| `/admin/assign-plan/` | `POST` | ❌ 401 | ❌ 403 | ✅ Admin | Directly assign/activate or create a custom discounted plan for a specific user ID |

---

## Supported Plan Types, Roles & Vertical Categories

### 1. Plan Type (`plan_type` / `planCategory` / `planType`)
The top-level model categorizing all monetization products across the platform:
- `SUBSCRIPTION` (**Subscription Plan**): Periodic recurring subscription tiers providing ongoing platform privileges and limits (Monthly, Quarterly, Yearly, Lifetime).
- `POST_PLAN` (**Post Plan**): Pay-per-post listing packages allowing users (Owners, Agents, Builders, Buyers) to purchase individual property post quotas.
- `SHOW_ON_TOP` (**Show on Top**): Top-slot search boost promotion packages (e.g. 7 Days, 15 Days, 30 Days) pinning properties to the top with a gold ⭐ Featured badge.
- `VERIFIED_TAG` (**Verified Tag**): On-site physical verification packages (Pay Once / One-Time fee). Only requires **Role Type** and **Price** (billing cycle, listing quotas, display order, popular badge, and status are omitted or auto-defaulted).

### 2. Target User Roles (`role_type` / `roleType`)
- `OWNER` (`Owner`)
- `AGENT` (`Agent` / `Builder Agent`)
- `BUILDER` (`Builder`)
- `SERVICE_PROVIDER` (`Service Provider`)
- `BUYER` (`Buyer`)

### 3. Service Provider Sub-Categories (`service_provider_type` / `serviceProviderType`)
*Required when `role_type` is `SERVICE_PROVIDER`*:
1. `Interior Designer`
2. `Painting Service`
3. `Civil Contractor`
4. `Plumbing Service`
5. `Electrical Service`
6. `Venue / Hall Rental`

### 4. Billing Cycles & Validity (`billing_cycle` / `billingCycle`)
- `MONTHLY` (30 days default)
- `QUARTERLY` (90 days default)
- `HALF_YEARLY` (180 days default)
- `YEARLY` (365 days default)
- `LIFETIME` (Perpetual validity, `expires_at = null`, `daysRemaining = 9999`)

---

## Quota Snapshotting, Grandfathering & Upward Upgrade Architecture

When a user subscribes, their quotas are snapshotted onto `UserSubscription`:
- `max_listings`: Snapshotted concurrent listing quota (999 = unlimited).
- `max_contact_reveals`: Snapshotted direct contact reveal allowance.
- `listing_duration_days`: Snapshotted live property listing duration.

### Asymmetric Grandfathering Rule:
1. **Downward Protection (Grandfathering)**: If an Admin reduces a plan's quota (e.g. from 5 listings to 2 listings), existing subscribers maintain their promised quota (`5`).
2. **Upward Upgrade Benefit**: If an Admin enhances a plan's quota (e.g. raises listing limits from 3 to 10 for all Pro subscribers), existing active subscribers automatically receive the upgraded quota (`10`).
3. **Contact Reveals Top-Up**: If an Admin increases `max_contact_reveals` on an active plan, all active subscribers receive an automatic wallet credit top-up for the difference (`new_reveals - old_reveals`).

---

## Endpoints Specification

### 1. List Plans (Public & Admin)
**GET** `/api/subscriptions/plans/`

#### Query Parameters:
- `?plan_type=SUBSCRIPTION` or `?plan_type=POST_PLAN` (or `?planCategory=Post Plan`)
- `?role=Owner` or `?role=SERVICE_PROVIDER` (or `?roleType=Owner`)
- `?service_provider_type=Interior Designer`
- `?billing_cycle=MONTHLY`
- `?search=Pro` or `?q=Pro`
- `?is_active=true` / `?is_active=false`
- `?all=true` (Admin: include inactive plans)
- `?tab=standard` (Admin: show standard public plans only)
- `?tab=custom` or `?tab=vip` (Admin: show targeted user-specific plans only)
- `?target_user=<id>` (Admin: filter by target user ID or pk)
- `?is_custom=true` / `?is_custom=false`

#### Response — 200 OK:
```json
[
  {
    "id": 1,
    "plan_type": "SUBSCRIPTION",
    "role_type": "OWNER",
    "name": "Owner Pro Monthly Subscription",
    "code": "owner-pro-monthly-subscription",
    "price": "1499.00",
    "currency": "INR",
    "billing_cycle": "MONTHLY",
    "duration_days": 30,
    "max_listings": 10,
    "max_contact_reveals": 30,
    "listing_duration_days": 60,
    "features": ["10 Listings", "20 Verified Listings"],
    "display_order": 1,
    "is_popular": true,
    "is_active": true,
    "planName": "Owner Pro Monthly Subscription",
    "planType": "Subscription Plan",
    "planCategory": "Subscription Plan",
    "roleType": "Owner",
    "billingCycle": "Monthly",
    "maxListings": 10,
    "contactReveals": 30,
    "listingDuration": 60,
    "displayOrder": 1,
    "popularBadge": true,
    "status": true
  },
  {
    "id": 2,
    "plan_type": "POST_PLAN",
    "role_type": "OWNER",
    "name": "Owner 3-Property Post Pack",
    "code": "owner-3-property-post-pack",
    "price": "1199.00",
    "currency": "INR",
    "billing_cycle": "MONTHLY",
    "duration_days": 45,
    "max_listings": 3,
    "max_contact_reveals": 25,
    "listing_duration_days": 45,
    "features": ["3 Property Listings", "45 Days Live Duration", "25 Direct Buyer Contacts"],
    "display_order": 2,
    "is_popular": true,
    "is_active": true,
    "planName": "Owner 3-Property Post Pack",
    "planType": "Post Plan",
    "planCategory": "Post Plan",
    "roleType": "Owner",
    "billingCycle": "Monthly",
    "maxListings": 3,
    "contactReveals": 25,
    "listingDuration": 45,
    "displayOrder": 2,
    "popularBadge": true,
    "status": true
  }
]
```

---

### 2. Create Plan (Admin Only)
**POST** `/api/subscriptions/plans/`

#### A. Create Subscription Plan Payload:
```json
{
  "planType": "Subscription Plan",
  "roleType": "Owner",
  "planName": "Owner Pro Monthly Subscription",
  "price": 1499.00,
  "billingCycle": "Monthly",
  "maxListings": 10,
  "contactReveals": 30,
  "listingDuration": 60,
  "features": ["10 Listings", "20 Verified Listings"],
  "displayOrder": 1,
  "popularBadge": true,
  "status": true
}
```

#### B. Create Post Plan Payload:
```json
{
  "planType": "Post Plan",
  "roleType": "Owner",
  "planName": "Single Property Post Pack",
  "price": 499.00,
  "billingCycle": "Monthly",
  "maxListings": 1,
  "contactReveals": 10,
  "listingDuration": 30,
  "features": ["1 Property Listing", "30 Days Live Duration", "10 Direct Buyer Contacts"],
  "displayOrder": 1,
  "popularBadge": false,
  "status": true
}
```

#### C. Create Show on Top (Boost) Plan Payload:
```json
{
  "planType": "Show on Top",
  "roleType": "Owner",
  "planName": "15 Days on Top",
  "price": 899.00,
  "durationDays": 15,
  "displayOrder": 1,
  "status": true
}
```

#### D. Create Verified Tag Plan Payload (Pay Once / One-Time):
> **Simplified One-Time Model**: Verified Tag is an on-site property physical verification fee charged per user role.
> Users pay once per property. No recurring `billingCycle`, `maxListings`, `features`, `displayOrder`, or `popularBadge` are required.
```json
{
  "planType": "Verified Tag",
  "roleType": "Owner",
  "price": 399.00
}
```
*Optional fields:*
- `"planName"`: defaults to `"{Role} Verified Tag"` (e.g. `"Owner Verified Tag"`)
- `"status"`: defaults to `true` (Active)

---

### 3. Update Plan (Admin Only)
**PATCH** or **PUT** `/api/subscriptions/plans/{id}/`

#### Mutation Safeguards:
- If plan has active subscribers, attempting to change `role_type` or `service_provider_type` returns `400 Bad Request` with an explanatory error.
- If `max_contact_reveals` is increased, active subscribers receive an automatic credit wallet top-up.

---

### 4. Delete Plan (Admin Only)
**DELETE** `/api/subscriptions/plans/{id}/`

#### Graceful Deactivation Handling:
- **If subscribers exist**: The plan is automatically deactivated (`is_active = false`), preserving subscriber records without DB cascade. Returns `200 OK`:
  ```json
  {
    "message": "Plan 'Pro Designer Plan' has active subscribers and cannot be permanently deleted. It has been automatically deactivated so new users cannot purchase it.",
    "action": "deactivated",
    "status": false,
    "is_active": false
  }
  ```
- **If 0 subscribers exist**: Permanently deleted from database. Returns `200 OK`:
  ```json
  {
    "message": "Plan 'Empty Plan' deleted successfully!",
    "detail": "Plan deleted successfully."
  }
  ```

---

### 5. Current User Subscription, Multi-Plan Breakdown & Quotas
**GET** `/api/subscriptions/my/` (aliases: `/api/subscriptions/my-subscription/`, `/api/subscription/my/`, `/api/subscriptions/current/`)

Returns the authenticated user's complete subscription status, including:
- **`taken_plans` / `takenPlans`**: Complete list of all plans currently taken or subscribed by the user across all product categories (`SUBSCRIPTION`, `POST_PLAN`, `VERIFIED_TAG`, `SHOW_ON_TOP`).
- **`taken_plans_by_type`**: Dictionary grouping taken plans into `subscription_plans`, `post_plans`, `verified_tag_plans`, and `show_on_top_plans`.
- **`available_plans` / `availablePlans`**: All active plans configured by Admin for this user's role and category, annotated with real-time status flags (`is_taken`, `taken_status`, `is_current_active`, `is_pending_payment`, `user_subscription_id`, `days_remaining`, `expires_at`).
- **`available_plans_by_type`**: Dictionary grouping available plans into `subscription_plans`, `post_plans`, `verified_tag_plans`, and `show_on_top_plans`.
- **Categorized Current Plans**: Direct references to `current_subscription_plan`, `current_post_plan`, `current_verified_tag_plan`, and `current_show_on_top_plan`.
- **Product Status Flags**: `has_active_subscription`, `has_active_post_plan`, `has_active_verified_tag`, `has_active_show_on_top`, `has_active_plan`.
- **Combined Listing Quota**: Accurately aggregates quotas of the base membership and any active ad post (`POST_PLAN`) packs (`total_allowed_listings`, `total_active_listings`, `remaining_listings`, `can_post_listing`).

#### Response — 200 OK:
```json
{
  "has_active_subscription": true,
  "hasActiveSubscription": true,
  "has_active_post_plan": true,
  "hasActivePostPlan": true,
  "has_active_verified_tag": true,
  "hasActiveVerifiedTag": true,
  "has_active_show_on_top": false,
  "hasActiveShowOnTop": false,
  "has_active_plan": true,
  "hasActivePlan": true,
  "can_post_listing": true,
  "canPostListing": true,
  "current_plan": "Owner Silver Subscription",
  "currentPlan": "Owner Silver Subscription",
  "current_subscription_plan": {
    "id": 101,
    "plan_id": 5,
    "name": "Owner Silver Subscription",
    "plan_type": "SUBSCRIPTION",
    "plan_type_label": "Subscription Plan",
    "price": 999.0,
    "status": "ACTIVE",
    "is_active": true,
    "days_remaining": 28,
    "max_listings": 10
  },
  "current_post_plan": {
    "id": 102,
    "plan_id": 6,
    "name": "Owner 5-Post Pack",
    "plan_type": "POST_PLAN",
    "plan_type_label": "Post Plan",
    "price": 499.0,
    "status": "ACTIVE",
    "is_active": true,
    "days_remaining": 58,
    "max_listings": 5
  },
  "current_verified_tag_plan": {
    "id": 103,
    "plan_id": 7,
    "name": "Owner Verified Tag",
    "plan_type": "VERIFIED_TAG",
    "plan_type_label": "Verified Tag",
    "price": 299.0,
    "status": "ACTIVE",
    "is_active": true,
    "days_remaining": 88
  },
  "current_show_on_top_plan": null,
  "taken_plans": [
    {
      "id": 103,
      "subscription_id": 103,
      "plan_id": 7,
      "name": "Owner Verified Tag",
      "plan_type": "VERIFIED_TAG",
      "plan_type_label": "Verified Tag",
      "price": 299.0,
      "status": "ACTIVE",
      "is_active": true,
      "days_remaining": 88
    },
    {
      "id": 102,
      "subscription_id": 102,
      "plan_id": 6,
      "name": "Owner 5-Post Pack",
      "plan_type": "POST_PLAN",
      "plan_type_label": "Post Plan",
      "price": 499.0,
      "status": "ACTIVE",
      "is_active": true,
      "days_remaining": 58
    },
    {
      "id": 101,
      "subscription_id": 101,
      "plan_id": 5,
      "name": "Owner Silver Subscription",
      "plan_type": "SUBSCRIPTION",
      "plan_type_label": "Subscription Plan",
      "price": 999.0,
      "status": "ACTIVE",
      "is_active": true,
      "days_remaining": 28
    }
  ],
  "taken_plans_by_type": {
    "subscription_plans": [...],
    "post_plans": [...],
    "verified_tag_plans": [...],
    "show_on_top_plans": []
  },
  "available_plans": [
    {
      "id": 5,
      "name": "Owner Silver Subscription",
      "plan_type": "SUBSCRIPTION",
      "price": "999.00",
      "is_taken": true,
      "taken_status": "ACTIVE",
      "is_current_active": true,
      "user_subscription_id": 101,
      "days_remaining": 28
    },
    {
      "id": 8,
      "name": "Owner Top Placement",
      "plan_type": "SHOW_ON_TOP",
      "price": "199.00",
      "is_taken": false,
      "taken_status": null,
      "is_current_active": false
    }
  ],
  "available_plans_by_type": {
    "subscription_plans": [...],
    "post_plans": [...],
    "verified_tag_plans": [...],
    "show_on_top_plans": [...]
  },
  "quota_usage": {
    "active_listings": 2,
    "activeListings": 2,
    "max_listings_allowed": 15,
    "maxListingsAllowed": 15,
    "total_allowed_listings": 15,
    "remaining_listings": 13,
    "remainingListings": 13,
    "listing_duration_days": 60,
    "contact_reveal_credits_remaining": 25
  }
}
```

---

### 5.1 Available Subscription Plans (Category Tailored)
**GET** `/api/subscriptions/plans/available/` (alias: `/api/auth/profile/subscription-plans/`)

Returns active plans configured by Admin for the authenticated user's role and vertical category (e.g. Plumbing, Painting, Electrical, etc.).
- **Multi-Plan Annotations**: Every plan item in the returned list includes contextual indicators:
  - `is_taken` (`bool`): `true` if the user currently has an active or pending subscription for this plan.
  - `taken_status` (`string|null`): `"ACTIVE"` or `"PENDING_PAYMENT"`.
  - `is_current_active` (`bool`): `true` if this specific plan is active right now.
  - `is_pending_payment` (`bool`): `true` if this plan has an unpaid payment link.
  - `user_subscription_id` (`int|null`): ID of the corresponding `UserSubscription` record.
  - `days_remaining` (`int`): Days remaining on the subscription.
- **Envelope Mode (`?envelope=true` / `?wrap=true`)**: Returns a grouped object containing both `available_plans`, `available_plans_by_type`, `taken_plans`, and `taken_plans_by_type`.

#### Response — 200 OK (Standard Flat List):
```json
[
  {
    "id": 128,
    "name": "Plumbing Pro Plan",
    "planName": "Plumbing Pro Plan",
    "plan_type": "SUBSCRIPTION",
    "plan_type_label": "Subscription Plan",
    "price": "1299.00",
    "duration_days": 30,
    "billing_cycle": "MONTHLY",
    "is_taken": true,
    "isTaken": true,
    "taken_status": "ACTIVE",
    "is_current_active": true,
    "isCurrentActive": true,
    "is_selected": true,
    "isSelected": true,
    "user_subscription_id": 101,
    "days_remaining": 24,
    "features": ["15 Listings", "50 Contact Reveals"]
  }
]
```

---

### 5.1.1 My Current & Pending Subscription
**GET** `/api/subscriptions/my/` (aliases: `/api/subscriptions/my-subscription/`, `/api/subscription/my/`)

Returns the authenticated user's current subscription details, remaining days, listing quotas, contact reveal wallet, and any pending admin-assigned plan with its direct Razorpay payment link.

#### Case A: User has Active Plan & Admin Assigned a New Pending Plan
When an admin generates a payment link for a new individual plan, this endpoint returns the admin's new plan under `current_plan` and `pending_plan`, while preserving the previous active subscription under `active_plan`:
```json
{
  "has_active_subscription": true,
  "hasActiveSubscription": true,
  "current_plan": "Admin Individual Enterprise Plan",
  "currentPlan": "Admin Individual Enterprise Plan",
  "plan_name": "Admin Individual Enterprise Plan",
  "planName": "Admin Individual Enterprise Plan",
  "active_plan": "VIP Executive Plan",
  "activePlan": "VIP Executive Plan",
  "active_plan_name": "VIP Executive Plan",
  "activePlanName": "VIP Executive Plan",
  "has_pending_payment_link": true,
  "hasPendingPaymentLink": true,
  "has_pending_plan": true,
  "hasPendingPlan": true,
  "is_pending_payment": true,
  "payment_link": "https://rzp.io/rzp/7YFirKP9",
  "paymentLink": "https://rzp.io/rzp/7YFirKP9",
  "payment_link_id": "plink_TdnRqzVrjwOHeO",
  "paymentLinkId": "plink_TdnRqzVrjwOHeO",
  "pending_plan": {
    "id": 226,
    "name": "Admin Individual Enterprise Plan",
    "planName": "Admin Individual Enterprise Plan",
    "price": "5999.00",
    "billing_cycle": "MONTHLY",
    "duration_days": 90,
    "max_listings": 100,
    "max_contact_reveals": 50
  },
  "pendingPlan": {
    "id": 226,
    "name": "Admin Individual Enterprise Plan",
    "price": "5999.00"
  },
  "pending_payment_amount": 5999.0,
  "pendingPaymentAmount": 5999.0,
  "quota": {
    "max_listings": 100,
    "max_contact_reveals": 50,
    "listing_duration_days": 60
  }
}
```

#### Case B: Normal Active Plan (No Pending Link)
```json
{
  "has_active_subscription": true,
  "current_plan": "VIP Executive Plan",
  "currentPlan": "VIP Executive Plan",
  "plan_name": "VIP Executive Plan",
  "active_plan": "VIP Executive Plan",
  "has_pending_payment_link": false,
  "has_pending_plan": false,
  "pending_plan": null,
  "days_remaining": 58,
  "quota": {
    "max_listings": 50,
    "max_contact_reveals": 30
  }
}
```

---

### 5.2 Select Subscription Plan (Client Self-Service)
**POST** `/api/subscriptions/select-plan/` (alias: `/api/auth/profile/select-plan/`)

When a user clicks on a plan in their Profile Settings:
1. Sets user subscription to `PENDING_PAYMENT` (or activates directly if ₹0 Free Plan).
2. Sets `user.plan_type = "PAID"` and `user.payment_status = "PENDING"`.
3. Dispatches an **In-App Notification** to the Admin indicating the client selected a plan.
4. Auto-fills all data when Admin clicks "Generate Payment" in Manage Clients.

#### Request Body:
```json
{
  "plan_id": 128
}
```

#### Response — 200 OK:
```json
{
  "message": "Plan 'Plumbing Pro Plan' selected successfully. Your selection is submitted to Admin for payment link generation.",
  "status": "PENDING_PAYMENT",
  "is_paid": true,
  "plan_id": 128,
  "plan_name": "Plumbing Pro Plan",
  "amount": 1299.0,
  "price": 1299.0,
  "currency": "INR",
  "duration_days": 30,
  "plan": { ... }
}
```

---

### 5.3 Pending Payment Link Interception & Auto-Unblocking Workflow

When an Admin generates a Razorpay payment link for a client, or when a user has an unpaid subscription payment pending, the system activates automated gating across the platform to prevent unpaid access while providing a seamless checkout path.

#### 1. Automatic Gating Behavior
- **Listing & Posting Interception**:
  When a user attempts to post a property listing (`POST /api/listings/`), register or post service listings (`POST /api/services/profile/`, `POST /api/services/listings/`), or publish builder projects (`POST /api/builder/projects/`) without completing their pending payment, the backend intercepts the request and responds with **`402 Payment Required`**:
  ```json
  {
    "detail": "A payment link has already been generated by admin for your subscription plan 'Plumbing Pro Plan' (₹1,299.00). Please complete your payment using the payment link to proceed.",
    "requires_subscription": true,
    "requiresSubscription": true,
    "code": "PAYMENT_PENDING",
    "payment_pending": true,
    "paymentPending": true,
    "has_pending_payment_link": true,
    "hasPendingPaymentLink": true,
    "payment_link": "https://rzp.io/rzp/7YFirKP9",
    "paymentLink": "https://rzp.io/rzp/7YFirKP9",
    "payment_link_id": "plink_TdnRqzVrjwOHeO",
    "paymentLinkId": "plink_TdnRqzVrjwOHeO",
    "pending_plan": {
      "id": 128,
      "name": "Plumbing Pro Plan",
      "price": "1299.00",
      "billing_cycle": "MONTHLY"
    },
    "pendingPlan": {
      "id": 128,
      "name": "Plumbing Pro Plan",
      "price": "1299.00",
      "billing_cycle": "MONTHLY"
    },
    "pending_payment_amount": 1299.0,
    "pendingPaymentAmount": 1299.0,
    "available_plans": [...]
  }
  ```
- **Eligibility Checks (`GET /api/listings/check-eligibility/`, `/api/builder/check-eligibility/`, `/api/services/check-eligibility/`)**:
  Returns:
  ```json
  {
    "eligible": false,
    "reason": "PAYMENT_PENDING",
    "code": "PAYMENT_PENDING",
    "has_pending_payment_link": true,
    "payment_link": "https://rzp.io/rzp/7YFirKP9"
  }
  ```

#### 2. Proactive Auto-Reconciliation on Read & Write
- Every call to `get_user_pending_payment_info(user)` or `get_or_assign_user_subscription(user)` triggers `LoginAccess.services.sync_user_payment_status`.
- If the payment was completed via Razorpay's hosted link:
  1. The backend automatically transitions `user.payment_status` to `"PAID"`.
  2. Clears `user.payment_link` and `user.payment_link_id`.
  3. Activates the pending subscription (`status = "ACTIVE"`).
  4. Allocates snapshotted listing quotas and contact reveal wallet credits.
  5. The next posting attempt succeeds immediately without requiring any admin intervention or page reload.

---

### 6. Subscribe to Plan
**POST** `/api/subscriptions/subscribe/`

- **Free Plan (₹0)**: Activates immediately; sets `plan_type="FREE"`, `payment_status="NOT_REQUIRED"`.
- **Paid Plan**: Returns a Razorpay Order ID for frontend checkout popup.

#### Request Body:
```json
{
  "plan_id": 2
}
```

#### Response — 200 OK (Paid Plan):
```json
{
  "is_paid": true,
  "isPaid": true,
  "order_id": "order_mock_OW180926001_1726639200",
  "orderId": "order_mock_OW180926001_1726639200",
  "amount": 1499.0,
  "amount_paise": 149900,
  "amountPaise": 149900,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_...",
  "razorpayKeyId": "rzp_test_..."
}
```

---

### 7. Verify Payment & Activate
**POST** `/api/subscriptions/verify-payment/`

#### Request Body:
```json
{
  "plan_id": 2,
  "razorpay_order_id": "order_mock_...",
  "razorpay_payment_id": "pay_mock_...",
  "razorpay_signature": "signature_hash..."
}
```

#### Response — 200 OK:
```json
{
  "message": "Payment verified! Pro Designer Plan is now active.",
  "subscription": {
    "id": 14,
    "planName": "Pro Designer Plan",
    "status": "ACTIVE",
    "maxListings": 20,
    "contactReveals": 50,
    "daysRemaining": 30,
    "isValid": true
  }
}
```

---

### 8. Self-Service Subscription Cancellation
**POST** `/api/subscriptions/cancel/` or `/api/subscriptions/my/cancel/`

Cancels the authenticated user's active subscription cleanly without database deletion.

#### Response — 200 OK:
```json
{
  "message": "Subscription successfully cancelled.",
  "status": "CANCELLED",
  "cancelled_count": 1
}
```

---

### 9. Toggle Auto-Renewal
**POST** `/api/subscriptions/toggle-auto-renew/` or `/api/subscriptions/my/auto-renew/`

#### Request Body (Optional explicit toggle):
```json
{
  "auto_renew": true
}
```

#### Response — 200 OK:
```json
{
  "message": "Auto-renewal successfully enabled.",
  "auto_renew": true,
  "autoRenew": true
}
```

---

### 10. Admin Subscribers List
**GET** `/api/subscriptions/admin/subscribers/`

Restricted to **Admin**. Automatically synchronizes past-due active records to `EXPIRED` and supports real-time search and role filtering.

#### Query Parameters:
- `?search=John` or `?q=John` — Searches across subscriber name, email, mobile number, user ID, and plan name.
- `?status=ACTIVE` / `?status=CANCELLED` / `?status=EXPIRED`
- `?role=OWNER` / `?role=SERVICE_PROVIDER` / `?role=BUILDER` / `?role=AGENT`

#### Response — 200 OK:
```json
[
  {
    "id": 14,
    "userId": "OW180926001",
    "userName": "John Doe",
    "userEmail": "john@example.com",
    "userMobile": "9876543210",
    "userRole": "OWNER",
    "planName": "Owner Gold Plan",
    "planRole": "OWNER",
    "planPrice": "1999.00",
    "status": "ACTIVE",
    "daysRemaining": 30,
    "maxListings": 10,
    "contactReveals": 25,
    "listingDuration": 60,
    "isValid": true,
    "autoRenew": false,
    "createdAt": "2026-09-18T10:00:00Z"
  }
]
```

---

## Personalized & Discounted Plans for Specific Users

Admins can create private, tailored, and discounted plans intended exclusively for an individual user by their `user_id`. This allows giving customer discounts (e.g., 50% VIP discount), special listing quotas, or personalized packages across all 4 plan types (`SUBSCRIPTION`, `POST_PLAN`, `SHOW_ON_TOP`, `VERIFIED_TAG`).

### Key Principles & Lifecycle Safeguards:
1. **Targeted Exclusivity**:
   - Setting `target_user_id` / `target_user` flags the plan as `is_custom = True`.
   - The plan is **completely hidden** from public plan listings and from other users of the same role.
   - When the target user checks their available plans (`GET /api/subscriptions/plans/available/`), the custom plan is pinned prominently at the top with discount badges and strikethrough original pricing.
   - Any checkout attempt by unauthorized users via `/api/subscriptions/subscribe/`, `/api/subscriptions/select-plan/`, `/api/subscriptions/verify-payment/`, or property listing publish endpoints returns `403 Forbidden`.
2. **Single-Use Redemption Safeguard**:
   - `single_use` (default: `true`) and `max_redemptions` (default: `1`).
   - When the targeted user successfully completes direct checkout or when the plan is activated, `redemption_count` is incremented.
   - Once `redemption_count >= max_redemptions`, the plan auto-deactivates (`is_active = False`), preventing repeating the discount indefinitely.
3. **Offer Expiration Deadline**:
   - `offer_expires_at` / `valid_until` (ISO timestamp, optional): Deals with a past expiry date automatically become invalid (`is_offer_valid: false`), are hidden from available plans, and are blocked at checkout with `400 Bad Request`.
4. **Discount Visualization**:
   - `original_price` (e.g. ₹2,999) + `price` (e.g. ₹999).
   - Backend auto-computes `discount_percentage` (e.g. 67%) and `has_discount: true`.
   - `discount_label` (e.g. "VIP Special Offer").
5. **Admin Catalog Separation (Tabs)**:
   - `GET /api/subscriptions/plans/?tab=standard` returns only standard public plans.
   - `GET /api/subscriptions/plans/?tab=custom` (or `?tab=vip`) returns only targeted user-specific plans.
6. **Automated User Notification**:
   - When a personalized plan is published for a user, the system automatically dispatches an In-App Notification alerting them to view and pay directly from their account.

---

### Admin Direct Assignment API
**POST** `/api/subscriptions/admin/assign-plan/` (Admin Only)

Directly assigns or creates a customized plan for a user, with support for instant activation (complimentary / cash / offline), Razorpay payment link generation, or publishing for the user to pay directly online.

#### Request Body:
```json
{
  "user_id": "SP1709260003",
  "plan_id": 5,
  "discounted_price": 999.00,
  "original_price": 2499.00,
  "discount_label": "VIP Discount",
  "duration_days": 30,
  "single_use": true,
  "max_redemptions": 1,
  "offer_expires_at": "2026-12-01T23:59:59Z",
  "action": "activate_now",
  "listing_id": "PROP10293",
  "notes": "Custom discount approved by senior management"
}
```

#### Parameters:
- `user_id` / `userId` (*string/int, required*): Target user's alphanumeric ID (e.g. `SP1709260003`) or integer ID.
- `plan_id` / `planId` (*int, optional*): Existing plan to clone or assign. If omitted, inline plan parameters (`name`, `plan_type`, `role_type`, `price`, etc.) are used to create a new custom plan.
- `discounted_price` / `price` (*decimal, optional*): Custom discounted price for this user.
- `original_price` / `originalPrice` (*decimal, optional*): Public price before discount (for strikethrough display).
- `discount_label` / `discountLabel` (*string, optional*): Custom badge label (e.g. "VIP 50% Off").
- `single_use` / `singleUse` (*boolean, optional, default: true*): Auto-deactivates after redemption limit is reached.
- `max_redemptions` / `maxRedemptions` (*int, optional, default: 1*): Maximum allowed checkouts.
- `offer_expires_at` / `offerExpiresAt` (*ISO datetime string, optional*): Deadline after which the offer expires.
- `action` (*string, optional*):
  - `"activate_now"` (default): Instantly activates the subscription without requiring online checkout.
  - `"payment_link"`: Generates a Razorpay payment link and sends it to the user.
- `listing_id` (*string/int, optional*): Specific property listing ID to link for `SHOW_ON_TOP` (pins property to top) or `VERIFIED_TAG` (marks property verified).

#### Response (201 Created):
```json
{
  "success": true,
  "message": "Plan 'Alice Exclusive Offer' successfully assigned and activated for Alice (OW1911260001).",
  "user": {
    "user_id": "OW1911260001",
    "name": "Alice",
    "role": "OWNER",
    "plan_type": "PAID",
    "payment_status": "PAID"
  },
  "plan": {
    "id": 142,
    "name": "Alice Exclusive Offer",
    "plan_type": "SUBSCRIPTION",
    "price": "999.00",
    "original_price": 2499.0,
    "discount_percentage": 60,
    "has_discount": true,
    "discount_label": "VIP Discount",
    "target_user_id": "OW1911260001",
    "is_custom": true
  },
  "subscription": {
    "id": 88,
    "status": "ACTIVE",
    "started_at": "2026-11-19T12:00:00Z",
    "expires_at": "2026-12-19T12:00:00Z",
    "max_listings": 15,
    "max_contact_reveals": 50
  }
}
```

---

## Periodic Celery Beat Sweep Task & Management Command

To ensure background lifecycle consistency, a periodic sweep task runs daily at midnight (`crontab(hour='0', minute='0')`):
1. **Transitions Past-Due Subscriptions**: Automatically marks active subscriptions with `expires_at <= now` as `EXPIRED`, deactivates past-due property listings and service listings, and dispatches `subscription_expired` alerts.
2. **Multi-Stage Renewal Reminders (7d, 3d, 1d)**: Scans active subscriptions expiring within 7 days and sends `subscription_expiring` reminder alerts across milestones:
   - **7 Days Before**: Renewal Advisory (*"Your plan expires in 7 days — renew early to maintain benefits"*)
   - **3 Days Before**: Urgent Warning (*"Your plan expires in 3 days — please renew soon"*)
   - **1 Day Before**: Final Notice (*"Your plan expires tomorrow — renew now to avoid deactivation"*)
   - **On Expiry**: Expired Alert (*"Your plan has expired — renew to reactivate listings"*)
3. **Multi-Channel Dispatching**:
   - **Branded HTML Email**: Delivered directly to the registered partner/user email address with direct renewal action button.
   - **In-App Notification**: Persistent bell dropdown alert directing to role-specific renewal dashboard (`/agent/subscription`, `/builder/subscription`, `/service-provider/subscription`, `/profile?tab=subscriptions`).
   - **FCM Mobile Push**: Dispatched to registered mobile devices.
   - **Cache Deduplication**: 48-hour per-tier Redis cache prevents duplicate notifications within the same milestone window.
4. **Auto-Deactivates Expired Property Listings & Services**: Queries live property listings and provider service listings with `expires_at <= now` and marks them inactive/expired.

- **Celery Beat Schedule**: `sweep-subscription-expiries` (configured in `CELERY_BEAT_SCHEDULE`).
- **Management Command**:
  ```bash
  python manage.py process_subscription_expiries
  ```

---

## Signals & Notification Dispatching

Located in [Subscriptions/signals.py](file:///d:/Work/citynest/citynest/Subscriptions/signals.py) and [Subscriptions/notifications/](file:///d:/Work/citynest/citynest/Subscriptions/notifications/):

### Triggered Events:
1. **`subscription_activated`**: Dispatched to user upon plan purchase, payment verification, or free tier activation. Includes snapshotted quotas, formatted expiry dates, and personalized discount metadata (`is_custom`, `original_price`, `discount_label`).
2. **`admin_new_subscription`**: Dispatched to all platform administrators when a user subscribes (includes subscriber details, plan details, and `is_custom` flag).
3. **`subscription_expiring`**: Dispatched at 7-day, 3-day, and 1-day milestones prior to plan expiration with branded email, in-app notification, and push notification.
4. **`subscription_cancelled`**: Dispatched to user upon self-service or admin cancellation.
5. **`subscription_expired`**: Dispatched to user when a subscription expires, notifying them to renew.
6. **`plan_created` / `plan_updated` / `plan_status_changed`**: Dispatched to external webhooks on plan catalog changes.
7. **`personalized_plan_offer`**: Triggered via `on_plan_saved` signal when a personalized plan is published for a target user (`created and target_user and is_active`). Dispatches multi-channel notification:
   - **In-App Notification**: Persistent bell dropdown alert with link to `/api/subscriptions/plans/available/`.
   - **Branded HTML Email**: Delivered directly to the target user's registered email address with the custom discount breakdown.
   - **FCM Push Notification**: Real-time push alert to user's registered mobile device.
   - **Webhook Dispatch**: Includes `is_custom`, `target_user_id`, `discount_label`, `original_price`, `single_use`, `max_redemptions`, `offer_expires_at`.
