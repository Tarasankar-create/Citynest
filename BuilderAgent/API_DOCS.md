# 🏢 CityNest — Builder Agent App API Documentation

The **`BuilderAgent`** app provides dedicated endpoints for **Builder Agents (Independent Brokers & Commercial Agents)** who possess dual listing capabilities—allowing them to list both individual **Properties** (`PropertyListing`) and complete development **Projects** (`BuilderProject`) under their licensed commercial agent account.

---

## 🚀 Base URL Paths
- `/api/builder-agent/` — Core Builder Agent dedicated routes

---

## 🛡️ Core Rules & Constraints

1. **Zero-Verified Tag Constraint (Broker Identity Isolation)**:
   - Independent Builder Agents are commercial brokers representing builders or owners; they do not hold legal title deeds or reside at the premises.
   - Therefore, **`request_verified_tag` is permanently forced to `false`** for all Builder Agent properties and master projects.
   - Physical on-site inspections, verification fees, slot bookings, field agents, and owner OTPs are **completely bypassed**.
   - Admin attempts to generate a physical verification payment link for an agent listing are strictly rejected with `400 Bad Request`.
2. **Decoupled Upfront Creation (No 402 Block on Drafting)**:
   - Verified Builder Agents can draft and queue properties and master projects for admin moderation without needing an upfront active subscription.
   - Listings queue as `moderation_status='pending'`, `is_active=false`, `requires_payment=true`.
3. **Approach B Field Locking on Approved Listings**:
   - Once approved by admin (`moderation_status='approved'`), **core identity and legal fields are locked** against direct tampering. Modifying locked fields returns `400 Bad Request` ("Approved listings cannot be modified directly. Core identity and legal fields require admin revision.").
   - **Operational fields remain editable** without taking live listings offline: pricing, rent, possession date, description, photos, and amenities.
4. **Needs Revision & Resubmission**:
   - When admin requests changes (`moderation_status='needs_revision'`), the agent can edit any fields and resubmit via dedicated resubmit endpoints.

---

## 📑 Summary of Endpoints

### 1. Properties Management & Lifecycle (`/api/builder-agent/properties/`)

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/properties/` | Builder Agent / Admin | List standalone properties created by the authenticated Builder Agent (`builder_project__isnull=True` by default; pass `?scope=all` or `?scope=project_unit` to customize) |
| `POST` | `/api/builder-agent/properties/` | Builder Agent / Admin | Create a new property listing (queues for admin moderation) |
| `GET` | `/api/builder-agent/properties/<listing_id>/` | Builder Agent / Admin | View full property listing details and contextualized `action_section` |
| `PUT/PATCH` | `/api/builder-agent/properties/<listing_id>/` | Builder Agent / Admin | Update property details (Approach B: core fields locked if approved) |
| `DELETE` | `/api/builder-agent/properties/<listing_id>/` | Builder Agent / Admin | Soft delete property listing |
| `POST` | `/api/builder-agent/properties/<listing_id>/resubmit/` | Builder Agent / Admin | Resubmit property for admin review after `needs_revision` |
| `GET` | `/api/builder-agent/properties/<listing_id>/payment-page/` | Builder Agent / Admin | Dedicated locked payment checkout page returning locked selected plan, override savings, 14-day timer, and quota reuse options |
| `POST` | `/api/builder-agent/properties/<listing_id>/extend-approval/` | Builder Agent / Admin | Self-service approval validity extension if plan was not activated within 14 days (blocked on custom override deals; max 1 extension allowed) |
| `POST` | `/api/builder-agent/properties/<listing_id>/activate-plan/` | Builder Agent / Admin | Post-approval plan activation: pooled quota reuse (₹0), free trial (₹0), or Razorpay paid checkout |
| `POST` | `/api/builder-agent/properties/<listing_id>/verify-plan-payment/` | Builder Agent / Admin | Verify Razorpay payment signature and publish approved property |
| `GET` | `/api/builder-agent/properties/<listing_id>/edit-request/` | Builder Agent / Admin | Check eligibility to submit a zero-downtime post-live edit request (Approach B) |
| `POST` | `/api/builder-agent/properties/<listing_id>/edit-request/` | Builder Agent / Admin | Submit proposed field modifications for approved live property with zero downtime |
| `POST` | `/api/builder-agent/properties/<listing_id>/edit-request/cancel/` | Builder Agent / Admin | Cancel an in-flight pending edit request |
| `POST` | `/api/builder-agent/properties/<listing_id>/renew/` | Builder Agent / Admin | Renew an expiring/expired property listing (custom override plans are non-renewable; standard renewal purges override flags) |
| `POST` | `/api/builder-agent/properties/<listing_id>/verify-renewal/` | Builder Agent / Admin | Verify Razorpay renewal payment and extend property expiry |

### 2. Project Units Dedicated Management (`/api/builder-agent/project-units/`)

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/project-units/` | Builder Agent / Admin | Dedicated endpoint listing all project unit listings created by the agent referencing developer projects (`?project_id=<id>` filter supported) |
| `POST` | `/api/builder-agent/project-units/` | Builder Agent / Admin | Post a new unit listing tagged to an existing developer project (requires no agent subscription; goes to developer for review) |

> **Project Unit Direct Publishing Workflow**:
> 1. **Tagging Without Subscription**: When an agent tags an active & approved developer project (`builder_project`), neither an agent subscription plan nor upfront payment is required (`requires_payment=False`, `payment_status='not_required'`). The listing is created with `moderation_status='awaiting_builder'` and `builder_approval_status='pending'`.
> 2. **Direct Publishing on Developer Approval**: When the developer approves the unit via `/api/builder/agent-requests/<listing_id>/approve/`, Admin moderation and agent subscription plan activation are skipped. The listing transitions directly to `moderation_status='approved'` and `is_active=True`, publishing live instantly.
> 3. **Quota Protection**: Project-tagged unit listings do not consume the agent's personal subscription listing quota.

### 3. Master Projects Association & Overview (`/api/builder-agent/projects/`)

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/projects/` | Builder Agent / Admin | List master projects associated with the agent (created, tagged with units, or approved co-broking). Enriched with `my_units_count` and `my_units` array |
| `POST` | `/api/builder-agent/projects/` | Builder Agent / Admin | Post a project listing (dispatches unit listing if existing project referenced) |
| `GET` | `/api/builder-agent/projects/<project_id>/` | Builder Agent / Admin | View master project details along with all of the agent's units in that project (`my_units`) |
| `PUT/PATCH` | `/api/builder-agent/projects/<project_id>/` | Builder Agent / Admin | Update project specifications (Approach B: core legal/RERA fields locked if approved) |
| `DELETE` | `/api/builder-agent/projects/<project_id>/` | Builder Agent / Admin | Soft delete master project |
| `DELETE` | `/api/builder-agent/projects/media/<media_id>/` | Builder Agent / Admin | Delete an unapproved project photo or brochure |
| `POST` | `/api/builder-agent/projects/<project_id>/resubmit/` | Builder Agent / Admin | Resubmit master project for admin review after `needs_revision` |
| `GET` | `/api/builder-agent/projects/<project_id>/payment-page/` | Builder Agent / Admin | Dedicated locked payment checkout page for master projects |
| `POST` | `/api/builder-agent/projects/<project_id>/extend-approval/` | Builder Agent / Admin | Self-service approval validity extension before plan activation (blocked on custom override deals; max 1 extension allowed) |
| `POST` | `/api/builder-agent/projects/<project_id>/activate-plan/` | Builder Agent / Admin | Post-approval plan activation: pooled quota reuse (₹0), free trial (₹0), or Razorpay paid checkout |
| `POST` | `/api/builder-agent/projects/<project_id>/verify-plan-payment/` | Builder Agent / Admin | Verify Razorpay payment signature and publish approved master project |
| `GET` | `/api/builder-agent/projects/<project_id>/edit-request/` | Builder Agent / Admin | Check eligibility to submit a zero-downtime post-live edit request for a master project |
| `POST` | `/api/builder-agent/projects/<project_id>/edit-request/` | Builder Agent / Admin | Submit proposed field modifications for approved live master project with zero downtime |
| `POST` | `/api/builder-agent/projects/<project_id>/edit-request/cancel/` | Builder Agent / Admin | Cancel an in-flight pending project edit request |
| `POST` | `/api/builder-agent/projects/<project_id>/renew/` | Builder Agent / Admin | Renew an expiring/expired master project (custom override plans are non-renewable; standard renewal purges override flags) |
| `POST` | `/api/builder-agent/projects/<project_id>/verify-renewal/` | Builder Agent / Admin | Verify Razorpay renewal payment and extend master project expiry |

### 3. Master Projects Unit Configurations & Inventory Management

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/projects/<project_id>/units/` | Builder Agent / Admin | List unit configurations (1BHK, 2BHK, 3BHK, Office) for a master project |
| `POST` | `/api/builder-agent/projects/<project_id>/units/` | Builder Agent / Admin | Create a new unit configuration |
| `GET/PATCH/DELETE` | `/api/builder-agent/projects/<project_id>/units/<config_id>/` | Builder Agent / Admin | Retrieve, update pricing/areas, or delete an individual unit configuration |
| `GET` | `/api/builder-agent/projects/<project_id>/inventory/` | Builder Agent / Admin | List individual unit inventory (Tower, Floor, Flat #, Status) |
| `POST` | `/api/builder-agent/projects/<project_id>/inventory/` | Builder Agent / Admin | Add single inventory unit |
| `GET/PATCH/DELETE` | `/api/builder-agent/projects/<project_id>/inventory/<unit_id>/` | Builder Agent / Admin | Retrieve, update status (`sold`, `booked`, `available`), or delete an inventory unit |
| `POST` | `/api/builder-agent/projects/<project_id>/inventory/bulk-upload/` | Builder Agent / Admin | Bulk import inventory units via JSON array |

### 4. Unified Leads & CRM (`/api/builder-agent/leads/`)

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/leads/` | Builder Agent / Admin | Unified CRM list of buyer inquiries across properties and projects (`?type=all\|property\|project`, `?status=...`, `?search=...`) |
| `GET` | `/api/builder-agent/leads/<lead_id>/` | Builder Agent / Admin | Retrieve lead detail (supports `prop_<id>` or `proj_<id>` or numeric id) |
| `PATCH` | `/api/builder-agent/leads/<lead_id>/` | Builder Agent / Admin | Update lead status (`contacted`, `site_visit_scheduled`, `qualified`, `closed`) and CRM notes |

### 5. Drafts, Eligibility, Pooled Quota & Dashboard Analytics

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET/POST/DELETE` | `/api/builder-agent/draft/` | Builder Agent / Admin | Draft form persistence for unfinished property or project listings |
| `GET` | `/api/builder-agent/check-subscription/` | Builder Agent / Admin | Check active plan, pooled listing quota allowance, and available plans |
| `GET` | `/api/builder-agent/eligibility/` | Builder Agent / Admin | Alias for `/check-subscription/` |
| `GET` | `/api/builder-agent/dashboard/` | Builder Agent / Admin | Consolidated KPI metrics (total properties, total projects, pooled quota, leads breakdown, recent leads) |

---

## 🔒 Approach B Field Locking Matrix

### Property Listings (`PropertyListing`)
- **Locked Core Identity Fields (when `moderation_status='approved'`)**:
  `listing_title`, `property_type`, `listing_type`, `city`, `locality`, `sub_locality`, `pincode`, `total_floors`, `floor_number`, `carpet_area`, `super_area`.
- **Editable Operational Fields (no offline demotion)**:
  `property_price` / `price`, `expected_rent` / `rent`, `price_unit`, `if_negotiable`, `maintenance_charges`, `security_deposit`, `description`, `furnishing`, `possession_status`, `available_from`, `amenities`, `custom_amenities`, `photos`, `media_images`, `video_url`, `is_active`.

### Master Projects (`BuilderProject`)
- **Locked Core Identity & Legal Fields (when `moderation_status='approved'`)**:
  `project_name`, `developer_name`, `rera_number`, `rera_certificate`, `city`, `locality`, `sub_locality`, `pincode`, `project_type`, `total_land_area`, `project_area`, `total_towers`, `number_of_towers`.
- **Editable Operational Fields (no offline demotion)**:
  `min_price`, `max_price`, `price`, `price_negotiable`, `description`, `project_status`, `possession_date`, `launch_date`, `amenities`, `custom_amenities`, `photos`, `brochure`, `video_url`, `is_active`.

---

## ⚡ Dual-Track Property Listing Lifecycle & State Machine

Builder Agents operate under a **Dual-Track Architecture** depending on whether they are listing independent standalone properties or authorized units tagged to developer projects:

```mermaid
flowchart TD
    Start([Builder Agent]) --> Choice{Listing Type?}
    
    %% Track 1: Standalone Property
    Choice -->|Standalone Property| T1_Draft[Stage 1: Form & Plan Selection\n• Locks selected_plan\n• Forces request_verified_tag=false]
    T1_Draft --> T1_Mod[Stage 2: Admin Moderation Review\n• APPROVE / REQUEST_REVISION / REJECT\n• PLAN_OVERRIDE: assigns role_type='BUILDER_AGENT'\n• REMOVE_OVERRIDE: restores selected_plan]
    T1_Mod -->|Approved| T1_PayPage[Stage 3: Locked Payment Page\n• can_change_plan: false\n• 14-day approval validity timer\n• Extension Guard: Overrides blocked, std max 1]
    T1_PayPage --> T1_Activate[Stage 4: Live Activation\n• Quota Reuse (₹0) / Trial (₹0) / Razorpay checkout\n• Sets is_active=true]
    T1_Activate --> T1_EditReq[Stage 5: Zero-Downtime Edit Request\n• Live listing stays online\n• Admin reviews & merges edits]
    T1_EditReq --> T1_Renew[Stage 6: Renewal Rules\n• Overrides non-renewable\n• Standard renewal purges override flags]

    %% Track 2: Project Unit
    Choice -->|Developer Project Unit| T2_Post[Stage 1: Tag Developer Project\n• requires_payment=false\n• moderation_status='awaiting_builder']
    T2_Post --> T2_DevReview[Stage 2: Developer Authorization\n• Developer reviews agent request]
    T2_DevReview -->|Developer Approves| T2_Live[Instant Live Publishing\n• Directly published live\n• Zero platform fee & zero quota deduction]
```

---

### Detailed Stage Breakdown (Track 1: Standalone Properties)

#### Stage 1: Drafting & Upfront Plan Selection
- The Builder Agent chooses their subscription plan (`selected_plan_id`) during initial property creation.
- **Zero-Verified Tag Enforced**: `request_verified_tag` is permanently forced to `false` for all Builder Agent listings. Physical inspection workflows, fees, and verification badges are completely bypassed.
- Listing is queued for admin moderation with `moderation_status='pending'`, `is_active=false`, and `requires_payment=true`.

#### Stage 2: Admin Moderation Review & Plan Overrides
- **Standard Moderation**: Admin reviews the listing and selects `APPROVE`, `REQUEST_REVISION`, or `REJECT`.
- **Admin Plan Override (`action: "PLAN_OVERRIDE"`)**:
  - Admin can grant custom pricing or promotional partner packages.
  - When a dynamic plan name is specified (`override_plan_name`), the platform automatically assigns `role_type="BUILDER_AGENT"` (and links `target_user=agent`), preventing unauthorized role contamination.
- **Admin Remove Override (`action: "REMOVE_OVERRIDE"`)**:
  - Reverts an active override deal back to the original `selected_plan`, safely purging all override pricing and notes while maintaining the listing's moderation status.

#### Stage 3: Dedicated Locked Payment Page
- **Endpoint**: `GET /api/builder-agent/properties/<listing_id>/payment-page/` (and `/projects/<project_id>/payment-page/`)
- **Locked Deal Contract**:
  - `can_change_plan: false` (agents cannot change or downgrade their plan at checkout).
  - Displays complete transparency: original catalog price, override price, discount amount, and savings percentage.
  - Provides a 14-day approval validity countdown timer (`approval_validity_remaining_seconds`).
- **Approval Validity Expiration Guards & Deadlock Breaker**:
  - If 14 days lapse without plan activation, the payment page returns `400 Bad Request` with `is_approval_expired: true`.
  - **Custom Override Guard**: Custom discounted/overridden listings **cannot self-extend with the discount** (`can_extend_approval: false`). However, the agent can pass `revert_override: true` to discard the expired custom discount and self-extend once under standard catalog pricing (`can_revert_override_to_extend: true`), or contact admin for re-approval.
  - **Standard Listing Guard**: Standard listings can self-extend validity at most once (`approval_extensions_count < 1`). Subsequent extension attempts return `400 Bad Request`.

#### Stage 4: Live Marketplace Activation
- Agents activate their approved listing via:
  1. **Pooled Commercial Quota**: `POST .../activate-plan/` with `use_quota: true` (instant activation, ₹0).
  2. **Free Trial Plan**: Instant activation if payable amount is ₹0.
  3. **Razorpay Online Checkout**: Generates order $\rightarrow$ verifies signature via `POST .../verify-plan-payment/` $\rightarrow$ marks `is_active=true` and sets `expires_at`.
  - *Tier Upgrade Quota Protection*: If an agent with active pack quota explicitly queues a listing under a separate paid tier upgrade (`selected_plan_id != active_sub.plan_id`), admin approval preserves payment required (`pending`) rather than silently consuming pack quota, allowing checkout at the desired tier.

#### Stage 5: Zero-Downtime Edit Request Workflow (Approach B)
- Live approved properties and master projects remain **100% active, searchable, and discoverable** on the public marketplace with zero platform downtime while proposed edits are pending review.
- **Endpoints**:
  - `GET /api/builder-agent/properties/<listing_id>/edit-request/`: Check eligibility to submit (`can_submit_edit_request`, `has_pending_edit_request`).
  - `POST /api/builder-agent/properties/<listing_id>/edit-request/`: Submit proposed field modifications and staged photos.
  - `POST /api/builder-agent/properties/<listing_id>/edit-request/cancel/`: Cancel an in-flight edit request.
- **Cycle-Scoped Quota**: One edit request is permitted per publication/approval cycle. Renewing an expired listing grants a fresh edit request allowance for the new publication term.
- **Developer Notification for Project Units**: When an agent proposes or merges an edit request on a unit tagged to a developer project, the developer receives real-time In-App notifications.
- **Admin Review & Merge**: Admin can `APPROVE` (merges validated fields into live record with zero downtime), `REJECT` (discards edits; listing remains live), or `REQUEST_REVISION`.

#### Stage 6: Hardened Renewal Rules
- **Override Plans Have No Renewal**: Custom discounted plans (`is_custom=True`) are strictly non-renewable. Attempting to renew an expired listing with a custom override plan returns `400 Bad Request` ("Custom override plans cannot be renewed.").
- **Standard Renewal Clears Overrides**: Renewing an item under a standard catalog plan permanently purges all override flags (`is_plan_overridden=False`, `override_plan=None`, `override_price=None`, `override_reason=""`).
- **7-Day Renewal Window**: Direct renewals are locked until $\le 7$ days remain before expiry. Expiry extension is non-destructive: $\max(\text{expires\_at}, \text{now}) + \text{renewal\_days}$.

---

## 💻 Sample Requests

### 1. Activating an Approved Property with Existing Quota
```http
POST /api/builder-agent/properties/LST882001-A1/activate-plan/
Authorization: Bearer <agent_token>
Content-Type: application/json

{
  "use_quota": true
}
```

**Response (`200 OK`)**:
```json
{
  "status": "published",
  "message": "Listing published successfully under your active 'Agent Commercial Dual Plan' pack quota!",
  "listing_id": "LST882001-A1",
  "is_active": true,
  "expires_at": "2026-11-12T23:59:59+05:30",
  "slots_remaining": 9,
  "used_active_pack": true
}
```

### 2. Resubmitting an Approved Property after Revisions
```http
POST /api/builder-agent/properties/LST882001-A1/resubmit/
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "Listing successfully resubmitted for admin review.",
  "listing": {
    "listing_id": "LST882001-A1",
    "moderation_status": "pending",
    "is_active": false
  }
}
```

### 3. Updating Operational Price on an Approved Listing (Approach B)
```http
PATCH /api/builder-agent/properties/LST882001-A1/
Authorization: Bearer <agent_token>
Content-Type: application/json

{
  "property_price": "22500000",
  "description": "Price reduced for Diwali festive season!"
}
```

**Response (`200 OK`)**:
```json
{
  "listing_id": "LST882001-A1",
  "property_price": "22500000.00",
  "is_active": true,
  "moderation_status": "approved"
}
```

Attempting to change `city` or `property_type`:
**Response (`400 Bad Request`)**:
```json
{
  "detail": "Approved listings cannot be modified directly. Core identity and legal fields require admin revision.",
  "city": "Approved listings cannot be modified directly."
}
```

### 4. Extending Approval Validity & Override Deadlock Resolution
```http
POST /api/builder-agent/properties/LST882001-A1/extend-approval/
Authorization: Bearer <agent_token>
Content-Type: application/json

{
  "revert_override": true
}
```

**Response when successfully extending standard listing or reverting expired override (`200 OK`)**:
```json
{
  "success": true,
  "message": "Approval validity successfully extended by 14 days under standard catalog pricing.",
  "listing_id": "LST882001-A1",
  "approval_valid_until": "2026-11-28T17:30:00Z",
  "extensions_count": 1,
  "max_extensions_allowed": 1,
  "can_extend_again": false
}
```

**Response when attempting to self-extend custom override deal without `revert_override` (`400 Bad Request`)**:
```json
{
  "error": "Custom discount deals cannot be self-extended once expired.",
  "code": "OVERRIDE_EXTENSION_BLOCKED",
  "can_revert_override_to_extend": true,
  "message": "You may pass 'revert_override': true to discard the expired custom discount and extend validity once under standard catalog pricing, or contact an administrator."
}
```

### 5. Checking & Submitting Zero-Downtime Edit Requests
#### Step 5A: Check Edit Request Eligibility
```http
GET /api/builder-agent/properties/LST882001-A1/edit-request/
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "can_submit_edit_request": true,
  "has_pending_edit_request": false,
  "cycle_started_at": "2026-11-14T10:00:00Z",
  "listing_status": "approved",
  "is_active": true
}
```

#### Step 5B: Submit Proposed Edits (Listing Remains 100% Live)
```http
POST /api/builder-agent/properties/LST882001-A1/edit-request/
Authorization: Bearer <agent_token>
Content-Type: application/json

{
  "proposed_data": {
    "carpet_area": 1250,
    "super_area": 1500,
    "description": "Updated floor configuration with extended balcony."
  },
  "reason_for_edit": "RERA revised balcony square footage."
}
```

**Response (`201 Created`)**:
```json
{
  "success": true,
  "message": "Edit request submitted for admin review. Your live listing remains active with zero downtime.",
  "change_id": "CHG-99014",
  "status": "pending",
  "live_listing_active": true
}
```

#### Step 5C: Cancel In-Flight Edit Request
```http
POST /api/builder-agent/properties/LST882001-A1/edit-request/cancel/
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "Change request cancelled successfully."
}
```

### 6. Master Project Zero-Downtime Edit Request
Builder Agents can also manage zero-downtime edit requests for their master projects under `/api/builder-agent/projects/<project_id>/edit-request/`:

```http
POST /api/builder-agent/projects/PRJ-1002/edit-request/
Authorization: Bearer <agent_token>
Content-Type: application/json

{
  "proposed_data": {
    "total_land_area": "12.5 Acres",
    "project_area": "500000 sq.ft."
  },
  "reason_for_edit": "Phase 2 land acquisition added to master project area."
}
```

**Response (`201 Created`)**:
```json
{
  "success": true,
  "message": "Project edit request submitted for admin review. Live project remains active with zero downtime.",
  "change_id": "CHG-99015",
  "status": "pending",
  "live_project_active": true
}
```

---

## 🔔 In-App Notifications & Alerts API

Builder Agents receive real-time and persistent in-app notifications for:
- **Listing & Project Moderation**: Approvals, rejection notices, modification requests (`needs_revision`).
- **Buyer Leads & Enquiries**: Direct notifications for property inquiries (`Enquiry`) and project leads (`BuilderLead`).
- **Subscription & Quota Alerts**: Low remaining slots, plan expiration warnings, renewal confirmations.

### 1. List In-App Notifications
```http
GET /api/builder-agent/notifications/?is_read=false&type=lead
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "success": true,
  "unread_count": 2,
  "total": 2,
  "results": [
    {
      "id": 104,
      "title": "New Lead!",
      "message": "Rahul Roy enquired for your project Metro View Tower.",
      "notification_type": "LEAD",
      "action_url": "/builder-agent/leads/proj_42",
      "is_read": false,
      "created_at": "2026-10-13T12:00:00Z"
    }
  ],
  "notifications": [...]
}
```

### 2. Mark Single Notification Read
```http
PATCH /api/builder-agent/notifications/104/read/
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "Notification marked as read.",
  "unread_count": 1,
  "notification": {
    "id": 104,
    "is_read": true
  }
}
```

### 3. Mark All Notifications Read
```http
POST /api/builder-agent/notifications/mark-all-read/
Authorization: Bearer <agent_token>
```

**Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "2 notification(s) marked as read.",
  "updated_count": 2,
  "unread_count": 0
}
```

---

## 🔄 Renewal Hardening, Dynamic Pricing & Quota Weighting

Builder Agents manage both individual properties and master projects under their unified commercial broker profile. Direct renewals and quota deductions adhere to the following hardened contracts:

### 1. 7-Day Renewal Window & Non-Destructive Extension
- Direct renewals via `POST /api/builder-agent/properties/<id>/renew/` or `POST /api/builder-agent/projects/<id>/renew/` are strictly locked until $\le 7$ days remain before expiry. Attempts prior to the 7-day window return `400 Bad Request`.
- Cumulative non-destructive extension: expiry is computed as $\max(\text{expires\_at}, \text{now}) + \text{renewal\_days}$ to preserve already paid days.

### 2. Dynamic Solution 1: Pack Price Overcharge Prevention
- When an agent originally published under a multi-listing pack (e.g. 10 listings for ₹4,999) and renews an individual listing/project via direct checkout (quota exhausted or `use_quota: false`):
  1. **Dynamic Catalog Resolution**: Automatically resolves an active single-item renewal plan (`max_listings=1`) matching the agent role (e.g. ₹499), returning `amount: 499.0` and `resolved_from_pack: true` instead of overcharging the ₹4,999 bundle rate.
  2. **Dynamic Per-Unit Proration**: If enabled via `ListingLifecycleConfig.enable_dynamic_unit_renewal=True` or plan features, dynamically calculates $\text{unit\_price} = \text{round}(\text{price} / \text{max\_listings}, 2)$ (e.g. ₹499.90) and returns `is_dynamic_unit_price: true`.
  3. **Plan Selection Prompt**: If no plan is linked or an unlimited pack is used without single plans, returns `requires_plan_selection: true` with `available_plans` and HTTP 400.

**Renewal Order Response (`200 OK`)**:
```json
{
  "status": "payment_required",
  "listing_id": "LST882001-A1",
  "plan_id": 14,
  "plan_name": "Commercial Single Property Renewal",
  "renewal_days": 30,
  "amount": 499.0,
  "previous_amount": 4999.0,
  "price_changed": true,
  "is_dynamic_unit_price": false,
  "resolved_from_pack": true,
  "order": {
    "razorpay_order_id": "order_H7x9K2pQ8L",
    "amount": 49900,
    "currency": "INR",
    "key_id": "rzp_test_mock"
  }
}
```

### 3. Dynamic Solution 2: Project Quota Weight Calculation
- In pooled commercial quotas, master projects consume dynamic quota slots configured via `ListingLifecycleConfig.project_quota_weight` (or overridden per plan):
  $$\text{total\_used} = \text{used\_properties} + (\text{used\_projects} \times \text{project\_weight}) + \text{used\_renewals}$$
- Available project slots scale independently from property slots:
  $$\text{project\_slots\_remaining} = \text{raw\_remaining} \mathbin{//} \text{project\_weight}$$
- **Asymmetric Quota Example**: With `project_quota_weight = 2` and 1 raw slot remaining:
  - `get_user_remaining_listing_slots`: returns `slots_remaining: 1`, `has_quota: true`.
  - `get_builder_remaining_project_slots`: returns `slots_remaining: 0`, `has_quota: false` (requires upgrading quota or selecting a paid plan).
- When a project is renewed using quota, `active_sub.used_renewal_slots` increments by `project_quota_weight`.

### 4. 48-Hour Public Grace Period
- When a property or master project expires, its public detail endpoint (`GET /api/listings/properties/public/<id>/` or `GET /api/builder/projects/public/<id>/`) remains accessible for 48 hours to preserve SEO rankings and buyer bookmarks.
- Buyer inquiries are temporarily paused with explicit grace period metadata:
```json
{
  "in_grace_period": true,
  "inquiries_closed": true,
  "can_enquire": false,
  "grace_period_notice": "Inquiries for this listing are temporarily paused while the agent updates their listing status."
}
```



### Builder Agent Property & Project Renewal Endpoints
- `POST /api/builder-agent/properties/<listing_id>/reapply-approval/`: Reapply for property listing approval after expiration.
- `POST /api/builder-agent/properties/<listing_id>/verify-renewal-payment/`: Verify Razorpay payment signature to renew commercial property listing duration.
- `POST /api/builder-agent/projects/<project_id>/reapply-approval/`: Reapply for project approval after expiration.
- `POST /api/builder-agent/projects/<project_id>/verify-renewal-payment/`: Verify Razorpay payment signature to renew commercial builder project duration.


---

## 5. Builder Agent Advertise With Us & Guaranteed Calendar Slot Booking

Licensed Builder Agents and commercial brokers can advertise exclusive mandates, commercial developments, or services through **Guaranteed Calendar Slot Booking** banner placements.

### Endpoints Overview

| Method | Endpoint | Role / Access | Description |
|---|---|---|---|
| `GET` | `/api/builder-agent/advertise/plans/` | Public / Builder Agent | Browse active promotional packages (`POST_PLAN`) |
| `GET` | `/api/builder-agent/advertise/calendar-availability/` | Public / Builder Agent | Check daily banner slot vacancies, active holds & continuous availability |
| `POST` | `/api/advertise/checkout-hold/` | Authenticated Agent | Temporarily lock dates for 15 minutes before checkout |
| `DELETE` | `/api/advertise/checkout-hold/` | Authenticated Agent | Release temporary 15-minute checkout reservation hold |
| `GET` | `/api/builder-agent/advertise/` | Builder Agent | List all advertisements created by the authenticated Builder Agent |
| `POST` | `/api/builder-agent/advertise/` | Builder Agent / Admin | Submit agent advertisement with existing form fields + upfront `planId` |
| `GET` | `/api/builder-agent/advertise/<id>/` | Builder Agent / Admin | Retrieve individual ad request details, live metrics & in-flight edit status |
| `POST` | `/api/builder-agent/advertise/<id>/media/` | Builder Agent / Admin | Upload high-resolution promotional banner artwork and creative media |
| `GET` | `/api/builder-agent/advertise/<id>/payment-page/` | Builder Agent / Admin | Post-approval checkout page with locked plan, crossed-out price & 48-hr countdown |
| `GET` | `/api/builder-agent/advertise/<id>/pay/` | Builder Agent / Admin | Alias to checkout page |
| `POST` | `/api/builder-agent/advertise/<id>/select-plan/` | Builder Agent | Select plan, lock dates, acquire 15-min hold, create Razorpay order |
| `POST` | `/api/builder-agent/advertise/<id>/verify-payment/` | Builder Agent / Admin | Verify Razorpay payment, auto-schedule or activate banner ad |
| `POST` | `/api/builder-agent/advertise/<id>/resubmit/` | Builder Agent | Resubmit ad after admin revision (resets lapsed dates) |
| `POST` | `/api/builder-agent/advertise/<id>/cancel/` | Builder Agent | Self-cancel ad request, release booked slot / hold, and trigger refund |
| `GET` | `/api/builder-agent/advertise/<id>/edit-request/` | Builder Agent / Admin | Check staging edit eligibility, in-flight draft, and visual diff |
| `POST` | `/api/builder-agent/advertise/<id>/edit-request/` | Builder Agent / Admin | Submit proposed modifications for live approved advertisement (Approach B: zero downtime, 1-lifetime limit) |
| `POST` | `/api/builder-agent/advertise/<id>/edit-request/cancel/` | Builder Agent / Admin | Withdraw in-flight advertisement edit request before review; restores edit quota |

### Complete 5-Step Workflow Specification

1. **Step 1: Upfront Ad Submission with Plan Selection**
   - **Form Fields (Preserved Exactly)**: `post_type`, optional `projectId` (authorized co-broking project), optional `listingId` (channel partner unit), `title`, `description`, `city`, `locality`, `publication_date` / `startDate`, `durationDays`, and `images`.
   - **Upfront Plan**: Includes `planId` / `selected_plan_id` on submission.
   - **Validation**: Linking `projectId` validates that the project is approved and active (`moderation_status == "approved"` and `is_active == True`).

2. **Step 2: Admin Moderation & Plan Override**
   - Admin reviews the ad request in the moderation queue alongside the selected plan.
   - Admin actions:
     - `APPROVE` (Standard): Locks original price and starts 48-hour payment countdown.
     - `APPROVE` with `PLAN_OVERRIDE`: Locks discounted override price (e.g. ~₹2,999~ **₹1,999**) with override reason.
     - `REQUEST_REVISION` (`NEEDS_REVISION`): Unlocks draft for direct editing.
     - `REJECT`: Terminates ad request with explanation.

3. **Step 3: Post-Approval Locked Checkout & Payment**
   - Agent accesses `/api/builder-agent/advertise/<id>/pay/` (or `/payment-page/`).
   - Plan is strictly locked (`can_change_plan = False`).
   - Agent acquires a 15-minute checkout hold (`POST /api/advertise/checkout-hold/`).
   - Agent verifies Razorpay payment (`POST /verify-payment/`).
   - System automatically activates banner (`ACTIVE`) if `start_date <= today`, or schedules it (`QUEUED`) if `start_date > today`.

4. **Step 4: Live Buyer Traffic & Real-Time Sync**
   - Homepage hero slider clicks direct buyers directly to the linked project (`/projects/{project_id}`) or property listing (`/properties/{listing_id}`) or agent landing page.
   - If a linked project sells out (`available_units == 0`) or is deactivated, or a linked listing is marked Sold/Rented, the campaign automatically pauses in real-time to protect the agent's ad budget, sending an In-App alert. When restocked, it auto-resumes.

5. **Step 5: Post-Approval Zero-Downtime Staging Edit Requests (Approach B)**
   - Active banners continue rotating on the homepage hero slider while proposed updates undergo admin review (`POST /api/builder-agent/advertise/<id>/edit-request/`).
   - Admin reviews visual diff at `GET /api/listings/admin/edit-requests/<change_id>/`.
   - On approval, changes merge atomically with dynamic end-date extension:
     $$\text{end\_date} = \text{start\_date} + \text{duration\_days}$$
   - Channel partners receive a 1-lifetime edit quota per ad (which can be withdrawn before review to restore quota, or reset by Admin).
