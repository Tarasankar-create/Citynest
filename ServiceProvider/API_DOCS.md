# Service Provider App — Directory, Registration, Service Listings, Bookings & Subscription API Documentation

The **`ServiceProvider`** app powers the full service partner ecosystem on CityNest:
- **Free Partner Onboarding & Business Profile** (`ARCHITECT`, `CONTRACTOR`, `PACKERS_MOVERS`, `VENUE_HALL`, `PEST_CONTROL`).
- **Paid Service Ad Offerings ("Post Listing")**: Subscription quota enforcement (`max_listings`), listing validity (`listing_duration_days`), and Admin moderation approval.
- **Admin Moderation & Approval Pipeline**: Review submitted listings, approve with custom validity periods, or reject with feedback reasons.
- **Public Search & Discovery**: Filterable directories for both registered business profiles and approved service listings.
- **Customer Quote Requests & Bookings CRM**: Real-time quotes, inquiry status tracking, and KPI dashboards.
- **Signals & Real-Time Notifications**: Celery-backed push (FCM), In-App Inbox (Navbar bell icon), and external webhooks for bookings, provider registrations, and service listing lifecycle changes.

---

## 🚀 Base URL
`/api/service-providers/` or `/api/services/`

---

## 📑 Complete Summary of Endpoints

### 1. Service Listings (Upfront Plan Selection, Moderation & Activation)
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/check-subscription/` | Authenticated | Checks partner verification status, upfront eligibility (`VERIFIED_FREE_SUBMISSION`), and active plan quota. |
| `POST` | `/service-listings/` | Authenticated | **Submit Service Listing with Plan**: Verified partners submit listing details + `selected_plan_id` together (`status: pending_approval`). |
| `GET` | `/service-listings/` | Authenticated | List all service listings posted by the logged-in provider. |
| `GET` | `/service-listings/<id>/` or `/venues/<id>/` | Authenticated | Retrieve a specific service listing owned by the provider. |
| `PATCH` | `/service-listings/<id>/` or `/venues/<id>/` | Authenticated | Update listing details (allowed while `pending_approval` or `needs_revision`; locked once approved). If approved/active, pass `{"request_edit": true}` to submit/update an edit request. |
| `GET` | `/service-listings/<id>/edit-request/` (or `/edit-requests/`) | Authenticated | Check cycle-scoped edit request eligibility (`can_submit_edit_request`, `can_update_pending_edit`) & list edit requests for this listing. |
| `POST` | `/service-listings/<id>/edit-request/` (or `/request-edit/`) | Authenticated | **Request Edit on Live/Approved Listing**: Submit proposed modifications (pricing, description, hours, halls, gallery photos) for admin review with zero downtime (1 request per cycle, resettable by Admin). |
| `POST` | `/service-listings/<id>/edit-request/cancel/` | Authenticated | Cancel an in-flight (`pending` or `needs_revision`) edit request prior to final admin decision. |
| `POST` | `/service-listings/<id>/resubmit/` or `/venues/<id>/resubmit/` | Authenticated | **Resubmit Listing** after updating fields requested by Admin (`needs_revision`). |
| `GET` | `/service-listings/<id>/payment-page/` or `/venues/<id>/payment-page/` | Authenticated | **Locked Payment Checkout Page**: Displays locked `selected_plan`, crossed-out catalog price & discounted override price, savings %, quota eligibility (`can_use_quota`), and 14-day validity timer (`can_change_plan: false`). |
| `POST` | `/service-listings/<id>/extend-approval/` or `/venues/<id>/extend-approval/` | Authenticated | Self-service 14-day approval validity extension (max 1 time, only on `approved` unpaid listings; overrides blocked unless `revert_override: true` is passed). |
| `GET` | `/service-listings/<id>/available-plans/` or `/venues/<id>/available-plans/` | Authenticated | View subscription plans configured for this category + active quota (`can_change_plan: false` & `auto_selected_plan: null` once plan is locked/overridden). |
| `POST` | `/service-listings/<id>/activate-plan/` or `/venues/<id>/activate-plan/` | Authenticated | **Activate Plan**: Consumes quota (₹0), activates free trial (₹0), or initiates Razorpay order at locked/override price. |
| `POST` | `/service-listings/<id>/verify-plan-payment/` or `/venues/<id>/verify-plan-payment/` | Authenticated | **Verify Payment & Publish**: Verifies Razorpay payment signature and immediately publishes listing to `active` (LIVE). |
| `POST` | `/service-listings/<id>/renew/` & `/verify-renewal-payment/` | Authenticated | Renew listing within 7-day expiry window (custom override plans are non-renewable; standard renewal clears override flags). |
| `DELETE` | `/service-listings/<id>/` | Authenticated | Deactivates service listing. Pass `?permanent=true` to permanently purge unbooked `draft` or `rejected` listings from DB. |
| `GET` | `/public/service-listings/` | Public | Public directory of approved, active service listings (`category`, `city`, `search`). Supports umbrella category filtering (`?category=venue_rental` matches all venue types) and optional pagination (`?page=1&page_size=20`). |
| `GET` | `/public/service-listings/<id>/` | Public | Public detail view of a single approved service listing. |

### 2. Admin Moderation & Approval
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/admin/service-listings/pending/` | Admin | List service listings awaiting review (filterable by `status`, `category`, `city`, `search`). |
| `POST` | `/admin/service-listings/<id>/approval/` | Admin | Moderate a service listing (`APPROVE`/`ACCEPT`, `NEEDS_REVISION`, `REJECT`, `PLAN_OVERRIDE`, `REMOVE_OVERRIDE`). |
| `GET` | `/admin/service-listings/edit-requests/` | Admin | List all edit requests awaiting admin moderation (`?status=pending|needs_revision|approved|rejected|all`). |
| `GET` | `/admin/service-listings/edit-requests/<request_id>/` | Admin | View details of an edit request with side-by-side current vs proposed values. |
| `POST` | `/admin/service-listings/edit-requests/<request_id>/review/` | Admin | Moderate edit requests (`approve`/`accept`, `reject`, `needs_revision`, `reset_quota`). Alias: `.../action/`. |
| `POST` | `/admin/service-listings/<id>/reset-edit-quota/` | Admin | Reset 1-per-cycle edit request quota directly for a listing without requiring a specific edit request ID. |
| `GET` | `/admin/` | Admin | List all registered service provider profiles with KYC status. |
| `GET` | `/admin/<id>/` | Admin | View complete KYC and profile details of a service provider. |
| `POST` | `/admin/<id>/verify/` | Admin | Verify or reject service provider KYC documents. |
| `POST` | `/admin/<id>/toggle-active/` | Admin | Enable or disable a service provider profile. |

### 3. Business Profile & Free Onboarding ("Services Listing")
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/profile/register/` or `/register/` | Authenticated | Free partner registration (basic business identity & contact info only; NO category, NO provider_type, NO services_offered required). Initial status: UNVERIFIED (`is_verified: false`). |
| `GET` | `/profile/my/` | Partner Only | Retrieve logged-in partner's registered business profile and operating hours. |
| `PUT` / `PATCH` | `/profile/my/` | Partner Only | Update business details, pricing, and operating hours. **Allowed while unverified; strictly locked (`403 Forbidden`) once verified.** |
| `GET` | `/public/` | Public | Search/filter registered business directory (`category`, `city`, `min_rating`, `is_featured`, `search`). |
| `GET` | `/public/<id_or_user_id>/` | Public | Deep business profile view with KYC badge, portfolio projects, hall details & gallery. |

### 4. Document Verification & Re-Submission
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/verification-status/` | Partner Only | Checks provider verification & KYC state, popup/banner flags, upload URLs, and list of flagged vs approved documents. |
| `POST` | `/submit-verification/` | Partner Only | **Dedicated Document Upload Step**: Uploads KYC documents (`pan_card`, `aadhar_card`, `trade_license`, `gst_certificate`) to initiate Admin review. |
| `POST` | `/upload-documents/` | Partner Only | Alias for `/submit-verification/`. |
| `POST` | `/resubmit-documents/` | Partner Only | Uploads fresh copies only for flagged/rejected KYC documents (e.g. `aadhar_card`), keeping valid ones approved. |
| `POST` | `/verify-cin/` | Partner Only | **Verify Corporate Identification Number (CIN)**: Live MCA registry verification for corporate service providers (accessible even after account is verified). *(alias: `/profile/verify-cin/`)* |

### 5. Portfolio Projects & Customer Bookings
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/portfolio/` | Partner Only | List portfolio projects. |
| `POST` | `/portfolio/` | Partner Only | Add a new portfolio work showcase (image, budget, area, description). |
| `DELETE` | `/portfolio/<id>/` | Partner Only | Remove a portfolio project. |
| `GET` | `/time-slots/` | Public | Dynamic 1-hour booking time slots based on provider business hours (`provider_id`, `service_id`, `date`). |
| `POST` | `/bookings/` | Public / Guest | Customer submits a quote request / booking for a provider. |
| `POST` | `/schedule-visit/` | Public / Guest | "Schedule a Visit" modal booking with `preferredTimeSlot` and `preferredDate`. |
| `GET` | `/bookings/` | Partner, Customer, Admin | List quote requests (Provider sees incoming, Customer sees submitted). |
| `PATCH` | `/bookings/<id>/` | Partner, Customer, Admin | Update request status (*new, contacted, quote_sent, confirmed, completed, cancelled*). |
| `POST` | `/bookings/<id>/complete/` | Customer, Partner, Admin | Mark service booking as completed (mitigates host gatekeeping and enables customer review submission). |
| `GET` | `/dashboard/stats/` | Partner, Admin | KPI metrics (Total requests, confirmed, completed, rating, reviews count). |

### 6. Venue Buyer Experience (Free Walkthrough & Custom Quote)
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/venues/<id_or_listing_id>/spaces/` | Public | Explore active halls/spaces of a venue with capacities, prices, and shifting times (`10am-1pm`, etc.). |
| `GET` | `/buyer/venue-visits/` | Authenticated Buyer | View history and active digital passes of all scheduled walkthrough visits. |

### 7. Ratings & Reviews (Verified Service Consumers)
| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/<id_or_user_id>/reviews/` | Public | List approved reviews for a provider with star breakdown and sub-category analytics. Filters: `?category=`, `?subcategory=`, `?service_type=`, `?rating=`, `?sort=newest\|highest\|lowest\|recommended`. |
| `POST` | `/<id_or_user_id>/reviews/` | Verified Client | Submit a rating (1.0 - 5.0), sub-ratings, title, comment, and before/after photos. Enforces completed service booking gate and self-review guard. |
| `GET` | `/reviews/my/` | Authenticated | List all reviews written by the logged-in user across all service providers. |
| `GET` | `/reviews/<id>/` | Review Author / Admin | View specific review details. |
| `PATCH` | `/reviews/<id>/` | Review Author | Edit own review within 30-day window (marks `isEdited=True`, audit trail, triggers profile rating recalculation). |
| `DELETE` | `/reviews/<id>/` | Review Author / Admin | Delete review (triggers real-time profile rating recalculation). |
| `POST` | `/reviews/<id>/reply/` | Provider Owner / Admin | Provider posts a public reply to a customer review. |
| `POST` | `/reviews/<id>/dispute/` | Provider Owner / Admin | Provider flags an unfair, fraudulent, or abusive review with reason and details. |
| `GET` | `/admin/reviews/` | Admin Only | Moderation directory of all reviews (`?is_approved=`, `?disputed=`, `?dispute_status=`, `?search=`). |
| `POST` | `/admin/reviews/<id>/moderate/` | Admin Only | Approve or hide review, or resolve dispute (`{"action": "uphold_dispute"\|"dismiss_dispute"}`). |

---

## 💡 Two Key Concepts: Business Profile vs. Post Service Listing

1. **Services Listing (Business Profile)**:
   - Created during free onboarding via `POST /api/service-providers/register/`.
   - Permanent presence on CityNest showing business information, license numbers, KYC verification badge, aggregate portfolio, and general services.
2. **Post Listing (Service Offerings / Venue Listings)**:
   - Posted via `POST /api/service-providers/service-listings/` (after business onboarding & verification).
   - **Upfront Plan Selection (Final Step)**: In the last step of creating a service listing, the verified provider selects a subscription plan (`selected_plan_id`), which is submitted alongside the service details (`status: pending_approval`, `is_active: false`).
   - **Admin Moderation & Plan Overrides**: Admin reviews both the service details and the chosen plan with 5 actions: `APPROVE` (`accept`), `REQUEST_REVISION` (`needs_revision`), `REJECT`, `PLAN_OVERRIDE` (custom discount pricing / targeted custom plan), and `REMOVE_OVERRIDE`.
   - **Locked Payment Page & Live Publication**: Once approved, the provider opens `GET /payment-page/` where plan switching is disabled (`can_change_plan: false`). If Admin applied an override, the original catalog price is returned crossed out (`is_crossed_out: true`) next to the highlighted custom discount price and savings percentage. After payment verification (or ₹0 quota/trial/waiver), the service goes **LIVE immediately**.
   - **Zero-Downtime Edit Requests**: Post-approval/live edits go through `POST /edit-request/`, keeping the live listing active with zero downtime while Admin reviews (`approve`, `reject`, `needs_revision`, `reset_quota`).

---

## 🛠 Service Listing Lifecycle & Paid Post API Details

### Check Subscription & Quota Eligibility
#### `GET /api/service-providers/check-subscription/`
**Headers:** `Authorization: Bearer <partner_token>`

#### Case A: Provider Unverified (Triggers Home Page / Dashboard Verification Popup)
If the service provider has not yet completed document verification, or if documents are under review / revision requested:
**Response (`200 OK`):**
```json
{
  "can_post": false,
  "is_listing": false,
  "can_post_listing": false,
  "requires_verification": true,
  "requires_subscription": false,
  "verification_status": "UNVERIFIED",
  "is_verified": false,
  "popup_required": true,
  "popup_title": "Profile Verification Required",
  "popup_message": "Please verify your profile and upload your documents before listing services.",
  "code": "VERIFICATION_REQUIRED",
  "detail": "Please verify your profile and upload your documents before listing services.",
  "flagged_documents": [],
  "approved_documents": [],
  "document_feedback": {},
  "max_allowed": 0,
  "total_allowed_listings": 0,
  "max_listings": 0,
  "active_listings_count": 0,
  "remaining_listings": 0,
  "available_plans": [...]
}
```

> **Note on Verification Codes & Popups:**
> - `code: "VERIFICATION_REQUIRED"` — Provider has registered but has not yet completed automated KYC verification.
> - `code: "VERIFICATION_PENDING"` — Automated verification in progress (Aadhaar OTP verified, awaiting PAN or vice versa).
> - `code: "VERIFICATION_REJECTED"` — Automated registry verification failed (mismatch or invalid credential). Details provided in error response.

#### Case B: Provider Verified — Upfront Plan Submission Enabled (`VERIFIED_FREE_SUBMISSION`)
Once verified (via KYC registry or Admin approval), partners can submit service listings along with their selected plan (`selected_plan_id`):
**Response (`200 OK`):**
```json
{
  "can_post": true,
  "is_listing": true,
  "can_post_listing": true,
  "requires_verification": false,
  "is_verified": true,
  "requires_subscription": false,
  "requires_plan_on_activation": false,
  "supports_upfront_plan_selection": true,
  "code": "VERIFIED_FREE_SUBMISSION",
  "detail": "You are verified and can submit your service listing with your selected plan for admin approval.",
  "available_plans": [...]
}
```

#### Case C: Provider Verified with Active Subscription Quota (`ACTIVE_SUBSCRIPTION` / `QUOTA_EXHAUSTED`)
When an active multi-listing subscription exists, eligibility returns remaining slot quota (`remaining_listings`, `max_allowed`, `active_listings_count`) alongside `available_plans` and `available_post_plans` (`can_post` remains `true` so partners can still submit listings with explicit plan selection).

---

### Post a New Service Listing
#### `POST /api/service-providers/service-listings/`
**Headers:** `Authorization: Bearer <partner_token>`  
**Body (Multipart or JSON):**
```json
{
  "title": "Comprehensive Termite & Cockroach Control",
  "provider_type": "pest_control",
  "business_name": "UltraShield Pest & Sanitization",
  "contact_person": "Sunil Mohanty",
  "phone": "9870001122",
  "email": "contact@ultrashield.in",
  "city": "Bhubaneswar",
  "state": "Odisha",
  "address": "Plot 102, Saheed Nagar",
  "pincode": "751007",
  "services_offered": ["Termite Treatment", "Cockroach Gel Baiting", "Bed Bug Removal"],
  "description": "Eco-friendly, odorless pest treatment with 1-year guarantee.",
  "price_starting": 1499.00,
  "price_unit": "per service",
  "selected_plan_id": 5
}
```

**Response (`201 Created` - Plan & Listing Awaiting Admin Approval):**
```json
{
  "message": "Service listing submitted successfully and is pending Admin approval.",
  "data": {
    "id": 12,
    "listing_id": "SRV-LST-202609-0005",
    "title": "Comprehensive Termite & Cockroach Control",
    "provider_type": "pest_control",
    "business_name": "UltraShield Pest & Sanitization",
    "city": "Bhubaneswar",
    "services_offered": ["Termite Treatment", "Cockroach Gel Baiting", "Bed Bug Removal"],
    "status": "pending_approval",
    "selected_plan": 5,
    "selected_plan_name": "Service Partner Standard 60D",
    "selected_plan_price": "2000.00",
    "requires_payment": true,
    "is_active": false,
    "listing_duration_days": 60,
    "action_section": {
      "type": "PENDING_APPROVAL",
      "status": "pending_approval",
      "label": "Under Admin Review",
      "can_edit": true,
      "is_locked": false
    },
    "created_at": "2026-09-23T10:13:30.123456+05:30"
  }
}
```

**Upfront Plan Selection Guardrails:**
- Selecting a non-`SERVICE_PROVIDER` plan or boost/verification add-on returns `400 Bad Request`.
- Selecting a ₹0 Free Trial plan when the provider already claimed their free trial returns `400 Bad Request` (`code: "FREE_TRIAL_EXHAUSTED"`) upfront so listings cannot deadlock after approval.

**Upfront Submission Verification Requirement:**
If the provider has not yet verified their profile & KYC documents, submission is rejected:
```json
{
  "detail": "Please complete your profile and document verification before posting service listings.",
  "code": "VERIFICATION_REQUIRED",
  "requires_verification": true,
  "verification_status": "UNVERIFIED"
}
```

**Duplicate Listing Guard:**
Providers cannot create or move (`PATCH`, `/resubmit/`, or Edit Request) duplicate non-rejected/non-expired listings in the exact same category and city:
```json
{
  "detail": "You already have an active or pending service listing for 'pest_control' in Bhubaneswar. Duplicate listings in the same category and city are not permitted.",
  "code": "DUPLICATE_LISTING"
}
```

#### Venue & Mandap Listings with Multiple Halls (`POST /api/service-providers/service-listings/`)
Providers can specify any number of halls/spaces under `spaces`. Each space can configure **any number of operational time slots / shifts**, which are automatically parsed and stored in concise aliases (e.g. `["10-9", "9-12"]`):

**Body Example (Multiple Halls with Custom Shifts):**
```json
{
  "provider_type": "mandap",
  "title": "Mandap Services in Bhubaneswar",
  "city": "Bhubaneswar",
  "venue_tier": "premium",
  "spaces": [
    {
      "name": "Main Mandap",
      "space_type": "mandap",
      "area_sqft": 3000,
      "price": 75000,
      "time_slots": ["10-9", "9-12"],
      "guest_capacity_min": 50,
      "guest_capacity_max": 500
    },
    {
      "name": "Open Lawn",
      "space_type": "open_lawn",
      "area_sqft": 5000,
      "price": 125000,
      "time_slots": ["10-1", "1-5", "6-11", "10-11"],
      "guest_capacity_min": 100,
      "guest_capacity_max": 1000
    }
  ]
}
```

> **Note on Flexible Shift Input Formats:**
> The `time_slots` array accepts any of:
> - Concise aliases: `["10-9", "9-12"]`
> - Standard 12-hour AM/PM strings: `["10:00 AM - 09:00 PM", "09:00 AM - 12:00 PM"]`
> - Short AM/PM labels: `["10am-9pm", "9am-12pm"]`
> - Presets: `["morning", "evening", "full_day"]`
> - Legacy single slot strings: `"time_slot": "10-9, 9-12"` or `"time_slot": "10am-1pm"`
>
> All inputs are normalized into concise aliases in `time_slots` and full structured metadata in `available_shifts`:
> ```json
> {
>   "id": 1,
>   "name": "Main Mandap",
>   "space_type": "mandap",
>   "area_sqft": 3000,
>   "price": 75000.0,
>   "time_slots": ["10-9", "9-12"],
>   "time_slots_formatted": ["10am-9pm", "9am-12pm"],
>   "time_slot": "10-9, 9-12",
>   "available_shifts": [
>     {
>       "alias": "10-9",
>       "slot": "10-9",
>       "short_label": "10am-9pm",
>       "display": "10:00 AM - 09:00 PM",
>       "start_time": "10:00",
>       "end_time": "21:00",
>       "price": 75000.0
>     },
>     {
>       "alias": "9-12",
>       "slot": "9-12",
>       "short_label": "9am-12pm",
>       "display": "09:00 AM - 12:00 PM",
>       "start_time": "09:00",
>       "end_time": "12:00",
>       "price": 75000.0
>     }
>   ]
> }
> ```

---

### Admin Moderation & Approval
#### `GET /api/service-providers/admin/service-listings/pending/`
**Query Parameters:**
- `status` (`pending_approval`, `approved`, `needs_revision`, `active`, `rejected`, `all`)
- `providerType` (`pest_control`, `architect`, `contractor`, `interior`, `paint`, `civil`, `plumbing`, `electrical`, `venue_rental`, `mandap`, `banquet`, etc.)
- `city`
- `search`

#### `POST /api/service-providers/admin/service-listings/<listing_id>/approval/`
Supports `approve`/`accept`, `needs_revision`, `reject`, `PLAN_OVERRIDE`, and `REMOVE_OVERRIDE`.

**Body Example (Approve or Apply Custom Override):**
```json
{
  "action": "PLAN_OVERRIDE",
  "override_plan_name": "Launch Partner 40% Off",
  "override_price": "1200.00",
  "override_duration_days": 90,
  "override_reason": "40% Launch Partner Discount",
  "admin_notes": "All KYC verified, approved with custom offer."
}
```
**Response (`200 OK` - Approved & Routed to Locked Checkout):**
```json
{
  "message": "Service listing SRV-LST-202609-0005 approved with custom plan override. Provider can complete payment on payment page.",
  "data": {
    "listing_id": "SRV-LST-202609-0005",
    "status": "approved",
    "is_active": false,
    "selected_plan": 5,
    "selected_plan_price": "2000.00",
    "is_plan_overridden": true,
    "override_plan_name": "Launch Partner 40% Off",
    "override_price": "1200.00",
    "approved_at": "2026-09-23T10:13:39.781571+05:30",
    "approval_valid_until": "2026-10-07T10:13:39.781571+05:30"
  }
}
```
*(Note: If on an eligible ₹0 Free Trial, ₹0 Admin waiver, or covered by existing active pack quota, approval activates directly to `status: "active"`, `is_active: true`.)*

---

---

## 🏛️ Venue & Hall Service Listing Flow (Mandap, Banquet, Convention)

The Venue & Hall service listing flow is specialized for multi-hall celebrations, catering packages, and shift timings.

### Step 1: Select Sub-Category (`provider_type`)
Available venue sub-categories:
* `mandap` (Wedding / Pooja Mandap)
* `convention_hall` (Convention & Exhibition Center)
* `banquet` (AC Banquet Hall)
* `party_hall` (Birthday / Gathering Party Hall)
* `open_lawn` (Outdoor Garden / Open Lawn)

### Step 2: Select Venue Tier (`venue_tier`)
* `luxury`
* `premium`
* `budget` (or `standard`)

### Step 3: Configure Halls & Specifications (`POST /api/service-providers/service-listings/`)
**Request Body:**
```json
{
  "provider_type": "mandap",
  "title": "Royal Heritage Palace & Lawns",
  "city": "Bhubaneswar",
  "state": "Odisha",
  "address": "Plot 42, Patia",
  "pincode": "751024",
  "venue_tier": "premium",
  "guest_capacity_min": 100,
  "guest_capacity_max": 1500,
  "advance_booking_percentage": 25.00,
  "cancellation_policy": "Full refund if cancelled 30 days prior. 50% refund within 15 days.",
  "amenities": ["AC", "Car Parking (200+)", "In-House Catering", "Bridal Dressing Room", "Power Backup (100%)", "DJ System"],
  "spaces": [
    {
      "name": "Grand Kohinoor Hall",
      "space_type": "banquet",
      "area_sqft": 4500,
      "price": 85000,
      "time_slots": ["10-1", "6-11"],
      "guest_capacity_min": 100,
      "guest_capacity_max": 600
    },
    {
      "name": "Royal Emerald Lawn",
      "space_type": "open_lawn",
      "area_sqft": 8000,
      "price": 120000,
      "time_slots": ["10-9", "6-11"],
      "guest_capacity_min": 200,
      "guest_capacity_max": 1500
    }
  ]
}
```

### Step 4: Admin Moderation & Plan Overrides
Admin reviews the service listing and its selected plan at `POST /api/service-providers/admin/service-listings/<id>/approval/`:
1. **Approve / Accept (`action: "approve"` or `"accept"`)**:
   - Sets status to `approved`, starts the 14-day `approval_valid_until` window, and sends the provider to `/payment-page/`.
   - If on an eligible ₹0 Free Trial or matching paid pack quota (without separate tier upgrade), auto-activates immediately to `active`.
2. **Plan Override (`action: "PLAN_OVERRIDE"`)**:
   - Admin overrides the selected pricing or assigns a custom partner plan (`override_price`, `override_plan_id`, or `override_plan_name`, `override_reason`).
   - Approved listing displays original plan crossed out (`is_crossed_out: true`) alongside custom discounted price on checkout.
3. **Remove Override (`action: "REMOVE_OVERRIDE"`)**:
   - Clears override pricing/flags and restores the provider's original `selected_plan`.
4. **Needs Revision (`action: "needs_revision"`)**:
   - Sets status to `needs_revision` and attaches `admin_feedback`. Provider edits & resubmits via `POST /resubmit/`.
5. **Reject (`action: "reject"`)**:
   - Sets status to `rejected` with `rejection_reason`.

### Step 5: Locked Payment Page, Approval Extension & Live Activation

```mermaid
flowchart LR
    A["Submitted with selected_plan_id\n(status: pending_approval)"] --> B{"Admin Moderation"}
    B -->|APPROVE / PLAN_OVERRIDE| C["GET /payment-page/\n• Original Price ~~crossed out~~\n• Custom Discount Price\n• 14-day validity timer"]
    C -->|Expired > 14d| D["POST /extend-approval/\n(pass revert_override: true for discounts)"]
    D --> C
    C --> E["POST /activate-plan/\n(Quota ₹0 / Trial ₹0 / Razorpay)"]
    E --> F["POST /verify-plan-payment/"]
    F --> G["status: active (LIVE!)"]
```

#### A. Dedicated Locked Payment Page
`GET /api/service-providers/service-listings/<id>/payment-page/` (or `/venues/<id>/payment-page/`)
```json
{
  "listing_id": "SRV-LST-202610-0012",
  "status": "approved",
  "can_change_plan": false,
  "can_activate_plan": true,
  "has_override": true,
  "is_plan_overridden": true,
  "original_plan": {
    "id": 5,
    "name": "Venue Partner Annual Pro",
    "price": 4999.0,
    "is_crossed_out": true
  },
  "payable_plan": {
    "id": 5,
    "name": "Venue Partner Annual Pro (Custom Offer)",
    "price": 2499.0,
    "is_override": true,
    "is_crossed_out": false
  },
  "discount_amount": 2500.0,
  "discount_percentage": 50.0,
  "override_reason": "Launch partner festive promotion",
  "amount_due": 2499.0,
  "approval_validity_remaining_seconds": 1209500
}
```

#### B. Self-Service Approval Extension & Override Deadlock Breaker
`POST /api/service-providers/service-listings/<id>/extend-approval/`
- Standard approved listings can self-extend validity once by 14 days (`{}`).
- Overridden deals **cannot** self-extend with the custom discount (`400 OVERRIDE_EXTENSION_BLOCKED`). Pass `{"revert_override": true}` to discard the expired discount and extend once under standard catalog pricing.

#### C. Activate Plan (Razorpay Order / Quota Reuse)
`POST /api/service-providers/venues/<id>/activate-plan/`
**Body:** `{}` (auto-uses locked `selected_plan` / `override_plan`; attempting to switch to another plan returns `400 Bad Request` with `can_change_plan: false`) or `{"use_quota": true}`
**Response (`200 OK`):**
```json
{
  "status": "payment_required",
  "razorpay_order_id": "order_mock_srv_123",
  "amount": 2499.0,
  "amount_paise": 249900,
  "plan_price": 2499.0,
  "original_price": 4999.0,
  "has_override": true,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_xxxx",
  "verify_url": "/api/service-providers/venues/SRV-LST-202610-0012/verify-plan-payment/"
}
```

#### D. Verify Payment & Go Live Immediately
`POST /api/service-providers/venues/<id>/verify-plan-payment/`
**Body:**
```json
{
  "razorpay_payment_id": "pay_test_987654",
  "razorpay_order_id": "order_mock_srv_123",
  "razorpay_signature": "mock_signature_valid"
}
```
**Response (`200 OK` - Directly LIVE!):**
```json
{
  "status": "published",
  "message": "Payment verified! Service listing SRV-LST-202610-0012 is now active and live.",
  "listing_id": "SRV-LST-202610-0012",
  "is_active": true,
  "payment_status": "paid",
  "amount_paid": 2499.0,
  "expires_at": "2027-10-30T23:59:59+05:30"
}
```

### Step 6: Zero-Downtime Edit Requests & Hardened Renewal
- **Cycle-Scoped Quota**: 1 edit request per publication/approval cycle (`created_at >= max(approved_at, renewed_at, edit_quota_reset_at)`).
- **Admin Edit Review Options (`POST /admin/service-listings/edit-requests/<id>/review/`)**:
  - `approve` (`accept`): Merges validated fields, staged gallery photos, and hall space updates into the live listing with zero downtime.
  - `reject`: Discards edits; live listing remains untouched.
  - `needs_revision`: Saves `revision_notes` so the provider can update and resubmit their in-flight edit request.
  - `reset_quota`: Resets the edit request cycle quota so the provider can submit a fresh edit request.
- **Hardened Renewal Rules**: Custom override plans (`is_custom=True` or overridden deals) cannot be renewed (`400 Bad Request`). Selecting and completing renewal under a standard catalog plan clears all override flags.

---
## 🛡️ Service Provider Document Verification, Onboarding & Re-Submission Flow

### Overview of Redesigned Flow
1. **Frictionless Registration (`POST /api/service-providers/register/`)**:
   - Only basic profile identity details (`business_name`, `owner_name`, `city`, `phone`, `email`).
   - **NO document uploads and NO business hours during registration**. Registration succeeds immediately and initial status is `UNVERIFIED` (`is_verified: false`).
2. **Profile Editing Allowed While Unverified (`PUT /api/service-providers/profile/my/`)**:
   - As long as the profile is unverified, the service provider can freely edit and update their profile details and prepare for verification.
   - **Once verified, core business identity fields (`business_name`, `owner_name`, `phone`, `email`) are locked from edits** (`403 Forbidden` with `code: "PROFILE_LOCKED_VERIFIED"`). Non-identity operational details (address, operating hours, bio, descriptions) remain editable.
   - **CIN Verification Exception**: Verified service providers holding a corporate entity can submit or verify their Corporate Identification Number (`cin_number`) via `PUT/PATCH /profile/my/`, `POST /submit-verification/`, or the dedicated `POST /verify-cin/` endpoint without encountering `PROFILE_LOCKED_VERIFIED`. Core identity fields (`pan_number`, `aadhar_number`, `gst_number`, `business_name`) remain strictly locked.
3. **Homepage / Dashboard Verification Popup**:
   - `GET /check-subscription/` and `GET /verification-status/` return `can_post: false`, `popup_required: true`, and `code: "VERIFICATION_REQUIRED"`.
   - The frontend prompts the provider with a modal: *"Verify your profile before listing services"* with a button to *"Upload Verification Documents"*.
4. **Dedicated KYC Document Verification Submission (`POST /api/service-providers/submit-verification/`)**:
   - Provider uploads mandatory documents (`pan_card` & `pan_number`, `aadhar_card` & `aadhar_number`), sets their official operating business hours (`business_start_time`, `business_end_time`), and attaches optional documents (`trade_license`, `gst_certificate`).
   - **Automated Instant Verification**: The endpoint immediately checks submitted PAN, Aadhaar, and GSTIN credentials against live government registries (Digio).
   - If verified, the profile is marked `VERIFIED` immediately, free plan is auto-assigned, Aadhaar is masked/hashed, and listings are unlocked. Zero manual admin review queue.
   - Non-verifiable documents (PDFs/trade licenses) are completely removed from mandatory verification blocking requirements.
5. **Granular Admin Document Verification (`POST /api/service-providers/admin/<id>/verify/`)**:
   - Admin reviews documents one by one.
   - If an issue is found (e.g. blurry Aadhaar card), Admin requests revision only for that document with specific remarks:
     ```json
     {
       "action": "REQUEST_REVISION",
       "reason": "Aadhaar card is blurred. Please re-upload a clear copy.",
       "document_feedback": {
         "pan_card": {"status": "APPROVED"},
         "aadhar_card": {"status": "REJECTED", "issue": "BLURRY", "remarks": "Aadhaar number unreadable."}
       }
     }
     ```
   - Valid documents (e.g. PAN card) remain approved and locked.
6. **Targeted Re-Submission (`POST /api/service-providers/resubmit-documents/`)**:
   - Provider uploads **only** the flagged document (e.g. `aadhar_card`).
   - The status updates to `UPDATED` and account moves back to `PENDING` review.
7. **Admin Approval & Automatic Free Plan Assignment**:
   - When verified (either automatically via live registry or approved by Admin), the system checks for an active Free Plan (`price = 0.00`).
   - If found, the Free Plan is **automatically assigned and activated** for the provider without requiring any manual subscription purchase step.
   - Provider can immediately create and post service listings up to their free plan limit (`max_listings`).

---

### 1. Business Profile Onboarding API (Frictionless Registration)
#### `POST /api/service-providers/profile/register/` (or `/api/service-providers/register/`)
**Headers:** `Authorization: Bearer <partner_token>`  
**Content-Type:** `application/json` or `multipart/form-data`

> **Key Rule**: **No primary service data (`category`, `provider_type`, or `services_offered`) is required or accepted during business onboarding.** Business onboarding establishes strictly the provider's baseline business identity and contact details. Specific services and their individual categories are posted separately under `POST /api/service-providers/service-listings/`.

**Request Body (JSON Example):**
```json
{
  "business_name": "Apex Home Services",
  "owner_name": "Rohan Kumar",
  "phone": "9876543210",
  "email": "rohan@example.com",
  "city": "Bhubaneswar",
  "state": "Odisha",
  "address": "Plot 102, Saheed Nagar",
  "pincode": "751007",
  "experience_years": 5,
  "about": "Professional home solutions and maintenance provider.",
  "business_start_time": "09:00",
  "business_end_time": "18:00"
}
```

*(Supports both snake_case and camelCase parameters e.g. `businessName`, `ownerName`, `phoneNumber`, `pinCode`, `businessStartTime`, `businessEndTime`, `startTime`, `endTime`). Note: `working_hours` is automatically calculated by the backend (e.g., `"09:00 AM - 06:00 PM"`). Optional files `logo` and `cover_image` may also be attached via `multipart/form-data`.*

**Response (`201 Created`):**
```json
{
  "message": "Your business profile verification request has been submitted for admin review.",
  "is_verified": false,
  "verification_status": "UNVERIFIED",
  "popup_required": true,
  "popup_title": "Business Profile Under Review",
  "popup_message": "Your business profile verification request has been submitted for admin review. Once approved, you can start posting service listings.",
  "submit_verification_url": "/api/service-providers/submit-verification/",
  "data": {
    "id": 45,
    "user_id": "USR-SP-2026-0045",
    "business_name": "Apex Pro Services",
    "owner_name": "Apex Partner",
    "phone": "9876543210",
    "email": "partner@example.com",
    "city": "Bhubaneswar",
    "state": "Odisha",
    "address": "Infocity Road, Patia",
    "pincode": "751024",
    "experience_years": 5,
    "price_starting": "500.00",
    "price_unit": "per visit",
    "about": "Professional home solutions and maintenance services provider.",
    "business_start_time": "09:00",
    "business_end_time": "17:00",
    "working_hours": "09:00 AM - 05:00 PM",
    "is_verified": false,
    "kyc_details": {
      "kyc_status": "pending"
    }
  }
}
```

---

### 2. Verification Status & Home Page Popup API
#### `GET /api/service-providers/verification-status/`
**Headers:** `Authorization: Bearer <partner_token>`

**Response (When Verification is Required):**
```json
{
  "user_id": 105,
  "role": "SERVICE_PROVIDER",
  "is_verified": false,
  "verification_status": "UNVERIFIED",
  "can_post_listings": false,
  "popup_required": true,
  "popup_title": "Profile Verification Required",
  "popup_message": "Please verify your profile by submitting your documents before listing services.",
  "banner_type": "warning",
  "document_feedback": {},
  "flagged_documents": [],
  "approved_documents": [],
  "required_documents": [
    "pan_card",
    "aadhar_card"
  ],
  "optional_documents": [
    "trade_license",
    "gst_certificate"
  ],
  "submit_verification_url": "/api/service-providers/submit-verification/",
  "resubmit_documents_url": "/api/service-providers/resubmit-documents/",
  "pan_card_url": "",
  "aadhar_card_url": "",
  "has_active_subscription": false,
  "active_plan": null,
  "profile_id": 42,
  "basic_info": {
    "business_name": "Elite Decor Studio",
    "businessName": "Elite Decor Studio",
    "owner_name": "Rohan Kumar",
    "ownerName": "Rohan Kumar",
    "phone": "9876543210",
    "phoneNumber": "9876543210",
    "email": "rohan@example.com",
    "address": "Plot 102, Saheed Nagar",
    "city": "Bhubaneswar",
    "state": "Odisha",
    "pincode": "751007",
    "pinCode": "751007",
    "operating_hours": "09:00 AM - 05:00 PM",
    "business_start_time": "09:00",
    "business_end_time": "17:00"
  },
  "business_name": "Elite Decor Studio",
  "businessName": "Elite Decor Studio",
  "owner_name": "Rohan Kumar",
  "ownerName": "Rohan Kumar",
  "phone": "9876543210",
  "phoneNumber": "9876543210",
  "email": "rohan@example.com",
  "address": "Plot 102, Saheed Nagar",
  "city": "Bhubaneswar",
  "state": "Odisha",
  "pincode": "751007",
  "pinCode": "751007"
}
```

---

### 2. Dedicated KYC Verification Document Submission API
#### `POST /api/service-providers/submit-verification/` (or `/upload-documents/`)
**Headers:** `Authorization: Bearer <partner_token>`  
**Content-Type:** `multipart/form-data`

Upload initial verification documents and optionally review/update basic business information to submit the account for Admin review.
> **Note**: Operating business hours (`business_start_time` and `business_end_time`) are configured during Business Onboarding (`POST /api/service-providers/profile/register/`) and are not part of document verification.

**Form Data Parameters:**
- `pan_number` *(required)*: e.g. `ABCDE1234F`
- `pan_card` *(required)*: Scanned PAN card file (PDF, PNG, JPG)
- `aadhar_number` *(required)*: e.g. `123456789012`
- `aadhar_card` *(required)*: Scanned Aadhaar card file (PDF, PNG, JPG)
- `business_name` / `businessName` *(optional, auto-filled)*: Business / Trade / Office name
- `owner_name` / `ownerName` *(optional, auto-filled)*: Owner / Managing partner name
- `phone` / `phoneNumber` *(optional, auto-filled)*: Primary contact phone number
- `email` *(optional, auto-filled)*: Contact email address
- `address` *(optional, auto-filled)*: Street address / office location
- `city` *(optional, auto-filled)*: City (e.g. `Bhubaneswar`)
- `state` *(optional, auto-filled)*: State (e.g. `Odisha`)
- `pincode` / `pinCode` *(optional, auto-filled)*: Postal pin code (e.g. `751007`)
- `trade_license` *(optional)*: Trade license / professional registration number
- `trade_license_file` *(optional)*: Trade license / certificate file
- `gst_number` *(optional)*: GSTIN registration number
- `gst_certificate` *(optional)*: GST certificate file

*(Supports both snake_case and camelCase parameters, e.g. `panCard`, `aadharCard`, `businessName`, `pinCode`, `tradeLicenseFile`, `gstCertificate`)*.

**Response (`200 OK` - Automated Verification Success):**
```json
{
  "message": "Business verification completed successfully via live registry. Your provider profile is now verified!",
  "verification_status": "VERIFIED",
  "is_verified": true,
  "document_feedback": {
    "pan_card": {
      "status": "APPROVED",
      "remarks": ""
    },
    "aadhar_card": {
      "status": "APPROVED",
      "remarks": ""
    }
  },
  "working_hours": "09:00 AM - 05:00 PM",
  "business_start_time": "09:00",
  "business_end_time": "17:00",
  "basic_info": {
    "business_name": "Elite Decor Studio",
    "owner_name": "Rohan Kumar",
    "phone": "9876543210",
    "email": "rohan@example.com",
    "address": "Plot 102, Saheed Nagar",
    "city": "Bhubaneswar",
    "state": "Odisha",
    "pincode": "751007"
  },
  "details": {
    "pan": {
      "success": true,
      "status": "VALID",
      "registered_name": "ROHAN KUMAR"
    },
    "aadhar": {
      "success": true,
      "status": "VALID",
      "masked_aadhar": "XXXX-XXXX-9012"
    }
  }
}
```

**Error Responses:**
- `400 Bad Request` (Name Mismatch, Invalid Format, or Credential Issue):
  ```json
  {
    "detail": "Name on PAN card does not match profile name.",
    "verification_status": "REJECTED",
    "is_verified": false
  }
  ```
- `403 Forbidden` (Suspended / Banned Partner Account):
  ```json
  {
    "detail": "Your account is currently suspended or banned. Verification cannot be requested. Please contact support."
  }
  ```
- `429 Too Many Requests` (Submission Cooldown):
  ```json
  {
    "detail": "Please wait at least 30 seconds before submitting another verification request."
  }
  ```
- `503 Service Unavailable` (Government Gateway Timeout):
  ```json
  {
    "detail": "Government verification registry (NSDL/ITD) is temporarily unreachable. Please retry in a few moments.",
    "retryable": true,
    "verification_status": "UNVERIFIED",
    "is_verified": false
  }
  ```
  "businessName": "Elite Decor Studio",
  "owner_name": "Rohan Kumar",
  "ownerName": "Rohan Kumar",
  "phone": "9876543210",
  "phoneNumber": "9876543210",
  "email": "rohan@example.com",
  "address": "Plot 102, Saheed Nagar",
  "city": "Bhubaneswar",
  "state": "Odisha",
  "pincode": "751007",
  "pinCode": "751007",
  "profile_id": 42
}
```

---

### 3. Provider Document Re-Submission API
#### `POST /api/service-providers/resubmit-documents/`
**Headers:** `Authorization: Bearer <partner_token>`  
**Content-Type:** `multipart/form-data`

Upload only the flagged document(s). Previously approved documents are preserved and locked.

**Form Data:**
- `aadhar_card`: Clear scanned PDF or image file (if Aadhaar was flagged)
- `pan_card`: *(optional, only if PAN was flagged)*
- `trade_license`: *(optional, only if trade license was flagged)*

**Response (`200 OK`):**
```json
{
  "message": "Updated document(s) (aadhar_card) submitted successfully. Platform admin will review them.",
  "verification_status": "PENDING",
  "updated_documents": [
    "aadhar_card"
  ],
  "document_feedback": {
    "pan_card": {
      "status": "APPROVED",
      "remarks": ""
    },
    "aadhar_card": {
      "status": "UPDATED"
    }
  }
}
```

---

### 4. Admin Business Onboarding Verification & Review API
#### `POST /api/service-providers/admin/<identifier>/verify/`
**Headers:** `Authorization: Bearer <admin_token>`

`<identifier>` can be the Service Provider Profile ID (integer, e.g. `3`), formatted ID (e.g. `SP-0003`), or User ID.

#### Example A: Request Revisions on Business Profile
```json
{
  "action": "needs_revision",
  "remarks": "Please provide clearer business address details and updated operating hours."
}
```
**Response (`200 OK`):**
```json
{
  "message": "Revision requested for service provider Royal Builders & Contractors.",
  "verification_status": "needs_revision",
  "is_verified": false,
  "admin_remarks": "Please provide clearer business address details and updated operating hours.",
  "data": {
    "id": 3,
    "business_name": "Royal Builders & Contractors",
    "is_verified": false,
    "verification_status": "needs_revision"
  }
}
```

#### Example B: Approve Business Onboarding
```json
{
  "action": "approve",
  "remarks": "All business details verified and approved."
}
```
**Response (`200 OK`):**
```json
{
  "message": "Service provider Royal Builders & Contractors has been approved successfully.",
  "verification_status": "approved",
  "is_verified": true,
  "data": {
    "id": 3,
    "business_name": "Royal Builders & Contractors",
    "is_verified": true,
    "verification_status": "approved"
  }
}
```

#### Example C: Reject Business Onboarding
```json
{
  "action": "reject",
  "reason": "Business documentation and credentials could not be verified."
}
```
**Response (`200 OK`):**
```json
{
  "message": "Service provider Royal Builders & Contractors onboarding has been rejected.",
  "verification_status": "rejected",
  "is_verified": false,
  "rejection_reason": "Business documentation and credentials could not be verified.",
  "data": {
    "id": 3,
    "business_name": "Royal Builders & Contractors",
    "is_verified": false,
    "verification_status": "rejected"
  }
}
```

---

### 4.1 Business Profile Resubmission API
#### `POST /api/service-providers/profile/resubmit/`
**Headers:** `Authorization: Bearer <partner_token>`

Allows service providers in `needs_revision` state to explicitly resubmit their business profile for admin review after making the requested updates.

**Response (`200 OK`):**
```json
{
  "message": "Your business profile has been resubmitted for admin review successfully.",
  "verification_status": "pending",
  "is_verified": false,
  "data": {
    "id": 3,
    "business_name": "Royal Builders & Contractors",
    "verification_status": "pending",
    "is_verified": false
  }
}
```

---

### 4.2 Admin Real-Time Metric Counters API
#### `GET /api/service-providers/admin/?metrics=true`
**Headers:** `Authorization: Bearer <admin_token>`

Returns real-time onboarding metrics across all registered service providers for admin dashboards.

**Response (`200 OK`):**
```json
{
  "total": 128,
  "pending": 14,
  "needs_revision": 5,
  "approved": 105,
  "rejected": 4
}
```

---

## ⏰ Service Provider Business Hours & Dynamic Booking Time Slots

Service providers configure their operating hours (e.g. `start_time: 9`, `end_time: 5`). When a buyer navigates to services (Civil, Maintenance, Plumbing, Electrical, Painting, etc.) and clicks **"Get Quote"** or **"Schedule a Visit"**, the **Preferred Time Slot** dropdown dynamically generates available 1-hour slots (e.g. `9-10`, `10-11`, `11-12`, `12-1`, `1-2`, `2-3`, `3-4`, `4-5`).

### 1. Dynamic Time Slots API
#### `GET /api/service-providers/time-slots/`
#### `GET /api/service-providers/<provider_id>/time-slots/`
#### `GET /api/service-providers/service-listings/<identifier>/time-slots/`

**Query Parameters:**
- `service_id` / `listing_id` *(optional)*: Specific service listing ID or listing code (e.g. `SRV-LST-202609-0005`).
- `provider_id` *(optional)*: Provider profile ID or user ID.
- `date` *(optional)*: Date in `YYYY-MM-DD` format (e.g. `2026-10-05`). If provided, checks database for existing bookings on that date and sets `is_booked: true` / `is_available: false`.

**Response (`200 OK`):**
```json
{
  "success": true,
  "provider_id": 1,
  "provider_name": "FastFix Plumbing & Electricals",
  "service_listing_id": 5,
  "service_title": "Complete Home Water Leakage Repair",
  "business_start_time": "09:00",
  "business_end_time": "17:00",
  "working_hours": "09:00 AM - 05:00 PM",
  "date": "2026-10-05",
  "time_slots_short": [
    "9-10",
    "10-11",
    "11-12",
    "12-1",
    "1-2",
    "2-3",
    "3-4",
    "4-5"
  ],
  "time_slots": [
    "09:00 AM - 10:00 AM",
    "10:00 AM - 11:00 AM",
    "11:00 AM - 12:00 PM",
    "12:00 PM - 01:00 PM",
    "01:00 PM - 02:00 PM",
    "02:00 PM - 03:00 PM",
    "03:00 PM - 04:00 PM",
    "04:00 PM - 05:00 PM"
  ],
  "slots": [
    {
      "slot": "09:00 AM - 10:00 AM",
      "short_label": "9-10",
      "start_time": "09:00",
      "end_time": "10:00",
      "is_booked": false,
      "is_available": true
    },
    {
      "slot": "10:00 AM - 11:00 AM",
      "short_label": "10-11",
      "start_time": "10:00",
      "end_time": "11:00",
      "is_booked": true,
      "is_available": false
    }
  ]
}
```

---

### 2. Updating Business Hours (Service Provider Profile)
#### `PUT /api/service-providers/profile/my/`
**Headers:** `Authorization: Bearer <partner_token>`

Both camelCase and snake_case keys are supported:
```json
{
  "businessStartTime": "09:00",
  "businessEndTime": "17:00"
}
```
*(Also accepts shorthand numbers e.g. `"businessStartTime": 9`, `"businessEndTime": 5` or `"5 PM"`)*.

---

### 3. Customer "Schedule a Visit" / "Get Quote" Booking API
#### `POST /api/service-providers/schedule-visit/` (or `/bookings/`, `/quote/`)
**Request Body:**
```json
{
  "service_id": 5,
  "preferredTimeSlot": "9-10",
  "preferredDate": "2026-10-05",
  "customerName": "Ramesh Patnaik",
  "customerMobile": "9876543210",
  "customerEmail": "ramesh@example.com",
  "projectDetails": "Kitchen drain pipe clogged, water overflowing"
}
```

**Response (`201 Created`):**
```json
{
  "success": true,
  "message": "Booking request sent to FastFix Plumbing & Electricals successfully! Our team will contact you shortly.",
  "booking_id": "BK-202609-0012",
  "data": {
    "id": 12,
    "booking_id": "BK-202609-0012",
    "provider": 1,
    "provider_name": "FastFix Plumbing & Electricals",
    "service_listing": 5,
    "service_listing_title": "Complete Home Water Leakage Repair",
    "customer_name": "Ramesh Patnaik",
    "customer_mobile": "9876543210",
    "customer_email": "ramesh@example.com",
    "preferred_time_slot": "9-10",
    "preferredTimeSlot": "9-10",
    "preferred_date": "2026-10-05",
    "preferredDate": "2026-10-05",
    "status": "new",
    "message": "Preferred Time Slot: 9-10 | Project Details: Kitchen drain pipe clogged, water overflowing"
  }
}
```

---

## 🔔 Signals & Real-Time Notification Pipeline

### 1. Automated Model Signals (`ServiceProvider/signals.py`)
All core entity state changes trigger automated Django `post_save` signals with Celery background queueing and synchronous fallback:

| Sender Model | Signal Trigger | Event | Notification Target | In-App Bell Type | Action Target URL |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ServiceProviderProfile` | `post_save` (created) | `created` | All Admins | `APPROVAL` | `/admin/service-providers/<id>` |
| `ServiceBooking` | `post_save` (created) | `created` | Provider User (`provider.user` or `service_listing.user`) & Admins | `SERVICE` / `LEAD` | `/service-provider/bookings` |

> **Provider Resolution & Notifications**: Both `POST /api/service-providers/bookings/` (slot booking) and `POST /api/service-providers/request-call/` (callback request) resolve the target provider from `service_listing.provider` or `service_listing.user.service_provider_profile`, dispatch deduplicated In-App + email notifications (`"New Slot Booking Request! 📅"` / `"New Callback Request! 📞"`), and appear in `GET /api/service-providers/bookings/` and `GET /api/service-providers/dashboard/stats/` via `Q(provider=profile) | Q(service_listing__user=user)`.
| `ProviderServiceListing` | `post_save` (created) | `submitted` | Active Admins | `APPROVAL` | `/admin/service-listings/<listing_id>/approval` |
| `ProviderServiceListing` | `post_save` (`NEEDS_REVISION` -> `PENDING_APPROVAL`) | `resubmitted` | Active Admins | `APPROVAL` | `/admin/service-listings/<listing_id>/approval` |
| `ProviderServiceListing` | `post_save` (`APPROVED` -> `PENDING_APPROVAL`) | `reapproval_requested` | Active Admins | `APPROVAL` | `/admin/service-listings/<listing_id>/approval` |
| `ProviderServiceListing` | `post_save` (status=`approved` or override updated) | `approved` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>/payment-page` |
| `ProviderServiceListing` | `post_save` (`APPROVED`, override removed) | `override_removed` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>/payment-page` |
| `ProviderServiceListing` | `post_save` (status=`active`) | `active` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>` |
| `ProviderServiceListing` | `post_save` (status=`needs_revision`) | `needs_revision` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>/edit` |
| `ProviderServiceListing` | `post_save` (payment_status=`pending_payment`) | `payment_pending` | Service Provider User | `APPROVAL` | Payment Link or `/services/dashboard/listings/<listing_id>` |
| `ProviderServiceListing` | `post_save` (status=`rejected`) | `rejected` | Service Provider User *(In-App + FCM + Webhook + Email)* | `SYSTEM` | `/services/dashboard/listings/<listing_id>` |
| `ProviderServiceListing` / `EditRequest` | Admin `reset_quota` / `/reset-edit-quota/` | `quota_reset` | Service Provider User *(In-App + FCM + Webhook + Email)* | `SYSTEM` | `/services/dashboard/listings/<listing_id>/edit-request` |
| `ProviderServiceListingEditRequest` | `post_save` (created) | `created` | Active Admins | `APPROVAL` | `/admin/service-listings/edit-requests/<id>` |
| `ProviderServiceListingEditRequest` | `post_save` (status=`approved`) | `approved` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>` |
| `ProviderServiceListingEditRequest` | `post_save` (status=`needs_revision`) | `needs_revision` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>/edit-request` |
| `ProviderServiceListingEditRequest` | `post_save` (status=`rejected`) | `rejected` | Service Provider User *(In-App + FCM + Webhook + Email)* | `APPROVAL` | `/services/dashboard/listings/<listing_id>` |
| `ProviderServiceListingEditRequest` | `post_save` (status=`cancelled`) | `cancelled` | Service Provider User | `APPROVAL` | `/services/dashboard/listings/<listing_id>` |

---

### 2. Verification & KYC Lifecycle Notifications (`LoginAccess/notifications/service.py`)
Triggered during provider onboarding and moderation workflows:

| Trigger Endpoint | Notification Event | Recipient | Channels | Purpose & Action |
| :--- | :--- | :--- | :--- | :--- |
| `POST /submit-verification/` | `kyc_verification_requested` | All Platform Admins | In-App, FCM Push, Webhook, Email | Alerts Admins that KYC verification documents are submitted for review. |
| `POST /resubmit-documents/` | `kyc_verification_requested` | All Platform Admins | In-App, FCM Push, Webhook, Email | Alerts Admins that updated versions of flagged documents have been uploaded. |
| `POST /admin/<id>/verify/` (Approve) | `kyc_verification_result` | Service Provider User | In-App, FCM Push, Webhook, Email | Congratulates provider on verification, confirms Free Plan activation, and unlocks service listings. |
| `POST /admin/<id>/verify/` (Revision) | `kyc_verification_result` | Service Provider User | In-App, FCM Push, Webhook, Email | Alerts provider of flagged documents and admin remarks requiring re-submission. |

---

### 3. Multi-Channel Delivery Channels
Every event is processed and delivered across multiple channels:
1. **In-App Notification Inbox (`InAppNotification`)**: Directly populates the navbar notification bell icon with badge counts.
2. **Push Notifications (`send_fcm_notification`)**: Dispatched to web and mobile FCM device tokens.
3. **Email Notifications (`send_notification_email`)**: Styled HTML email notifications sent to user email or platform admin address.
4. **Webhooks (`post_webhook`)**: Broadcasts real-time events to integrated external CRM/analytics endpoints.

---

## 🏛️ Venues & Celebrations: Multi-Tier, Dynamic Pricing, Hall Lock & Shifting Time

Venues & Celebrations (`mandap`, `banquet`, `convention`, `party_hall`, `open_lawn`) feature a dedicated lifecycle:
1. **Establishment Tiering**: Providers choose `budget`, `premium`, or `luxury`.
2. **Platform Listing Fee (Option B)**:
   - **Budget**: Base ₹1.50 / sqft (Minimum floor: ₹15,000)
   - **Premium**: Base ₹3.00 / sqft (Minimum floor: ₹35,000)
   - **Luxury**: Base ₹5.50 / sqft (Minimum floor: ₹75,000)
3. **Hall Inventory Lock**:
   - Once a listing fee is paid (`payment_status == 'paid'` or `status == 'active'`), the hall inventory is strictly locked. Providers cannot add unauthorized extra halls without purchasing an upgrade from Admin.
4. **Standardized Shifting Time (`10am-1pm`)**:
   - Shift times are formatted concisely without spaces in lowercase: e.g. `10am-1pm`, `1pm-5pm`, `6pm-11pm`, `10am-11pm`.
   - Both snake_case and camelCase aliases are supported: `shifting_time` and `shiftingTime`, `shift_time_short` and `shiftTimeShort`.
   - Intelligent parser accepts: `10am-1pm`, `10:00 AM - 01:00 PM`, `10-1`, `Morning (10am-1pm)`, presets (`morning`, `afternoon`, `evening`, `full_day`), and discrete `start_time` / `end_time`.

### Standard Shift Presets
| Preset ID | Shifting Time | Start Time | End Time | Display Label |
| :--- | :--- | :--- | :--- | :--- |
| `morning` | `10am-1pm` | `10:00` | `13:00` | `Morning (10am-1pm)` |
| `afternoon` | `1pm-5pm` | `13:00` | `17:00` | `Afternoon (1pm-5pm)` |
| `evening` | `6pm-11pm` | `18:00` | `23:00` | `Evening (6pm-11pm)` |
| `full_day` | `10am-11pm` | `10:00` | `23:00` | `Full Day (10am-11pm)` |

### Dynamic Pricing & Shift Calculator Endpoint
#### `POST /api/service-providers/venues/calculate-price/`
**Request Payload:**
```json
{
  "tier": "luxury",
  "spaces": [
    {
      "name": "Main Darbar Hall",
      "area_sqft": 5000,
      "shifting_time": "10am-1pm"
    },
    {
      "name": "Open Sky Lawn",
      "area_sqft": 8000,
      "shifting_time": "6pm-11pm"
    }
  ]
}
```

**Response (`200 OK`):**
```json
{
  "tier": "luxury",
  "spaces": [
    {
      "name": "Main Darbar Hall",
      "space_type": "hall",
      "area_sqft": 5000.0,
      "rate_per_sqft": 5.5,
      "calculated_price": 75000.0,
      "suggested_listing_fee": 75000.0,
      "shifting_time": "10am-1pm",
      "shiftingTime": "10am-1pm",
      "shift_time_short": "10am-1pm",
      "start_time": "10:00",
      "end_time": "13:00"
    },
    {
      "name": "Open Sky Lawn",
      "space_type": "hall",
      "area_sqft": 8000.0,
      "rate_per_sqft": 5.5,
      "calculated_price": 75000.0,
      "suggested_listing_fee": 75000.0,
      "shifting_time": "6pm-11pm",
      "shiftingTime": "6pm-11pm",
      "shift_time_short": "6pm-11pm",
      "start_time": "18:00",
      "end_time": "23:00"
    }
  ],
  "total_calculated_price": 150000.0,
  "total_suggested_listing_fee": 150000.0,
  "currency": "INR",
  "standard_shifts": [
    { "id": "morning", "label": "Morning Shift", "shifting_time": "10am-1pm", "start_time": "10:00", "end_time": "13:00", "display": "Morning (10am-1pm)" },
    { "id": "afternoon", "label": "Afternoon Shift", "shifting_time": "1pm-5pm", "start_time": "13:00", "end_time": "17:00", "display": "Afternoon (1pm-5pm)" },
    { "id": "evening", "label": "Evening Shift", "shifting_time": "6pm-11pm", "start_time": "18:00", "end_time": "23:00", "display": "Evening (6pm-11pm)" },
    { "id": "full_day", "label": "Full Day", "shifting_time": "10am-11pm", "start_time": "10:00", "end_time": "23:00", "display": "Full Day (10am-11pm)" }
  ]
}
```

---

## 🎟️ Venue Buyer Experience: Schedule Free Walkthrough & Custom Quote (Option 2)

CityNest implements a **Zero-Friction Buyer Experience** (**Option 2**) for event hosts and buyers seeking venues (`mandap`, `banquet`, `convention`, `party_hall`, `open_lawn`).

### Why Option 2?
- **No Online Token Payment Required**: Event hosts do not pay upfront advance tokens online on an unfamiliar venue.
- **Physical Venue Inspection**: High-ticket bookings (e.g. ₹50,000 to ₹15,00,000) require couples and families to inspect stage dimensions, lighting, parking facilities, and bridal rooms in person.
- **Digital Walkthrough Pass**: When the buyer books a walkthrough appointment, CityNest instantly issues a digital appointment pass with the venue manager's direct contact, venue address, and one-tap Google Maps directions.
- **Mutual Automated Notifications**: Both the venue manager and the buyer receive instant real-time in-app alerts.

---

### 1. View Venue Spaces, Capacities & Shifting Times
#### `GET /api/service-providers/venues/<id_or_listing_id>/spaces/`
**Access:** Public / Anyone

Returns the active halls/lawns belonging to the venue with capacities, area, pricing, multiple configured operational time slots (`time_slots: ["10-1", "6-11"]`), turnaround cleaning buffers, and structured shift definitions (`available_shifts`).

> **Query Parameters:**
> - `event_date` (`YYYY-MM-DD`, optional): When provided, evaluates live schedule availability for each shift:
>   - `"available"`: 0 inquiries ahead (ready to book as primary lead).
>   - `"waitlist"`: Active inquiry already scheduled (join queue).
>   - `"booked"`: Confirmed reservation exists (shift locked).

**Sample Request:**
`GET /api/service-providers/venues/SRV-LST0510260001/spaces/?event_date=2026-12-10`

**Sample Response (`200 OK`):**
```json
{
  "venue_id": 14,
  "listing_id": "SRV-LST0510260001",
  "title": "Mayfair Lagoon Luxury Banquet & Lawn",
  "venue_tier": "luxury",
  "city": "Bhubaneswar",
  "address": "Jaydev Vihar, Bhubaneswar, Odisha 751013",
  "standard_shifts": [
    { "id": "morning", "label": "Morning Shift", "shifting_time": "10am-1pm", "start_time": "10:00", "end_time": "13:00", "display": "Morning (10am-1pm)" },
    { "id": "afternoon", "label": "Afternoon Shift", "shifting_time": "1pm-5pm", "start_time": "13:00", "end_time": "17:00", "display": "Afternoon (1pm-5pm)" },
    { "id": "evening", "label": "Evening Shift", "shifting_time": "6pm-11pm", "start_time": "18:00", "end_time": "23:00", "display": "Evening (6pm-11pm)" },
    { "id": "full_day", "label": "Full Day", "shifting_time": "10am-11pm", "start_time": "10:00", "end_time": "23:00", "display": "Full Day (10am-11pm)" }
  ],
  "spaces_count": 2,
  "spaces": [
    {
      "id": 21,
      "name": "Crystal Ballroom",
      "space_type": "hall",
      "area_sqft": 4000,
      "price": 75000.0,
      "turnaround_buffer_minutes": 30,
      "time_slots": ["10-1", "6-11"],
      "time_slots_formatted": ["10am-1pm", "6pm-11pm"],
      "shifting_time": "10am-1pm",
      "shift_time_short": "10am-1pm",
      "available_shifts": [
        {
          "alias": "10-1",
          "slot": "10-1",
          "short_label": "10am-1pm",
          "display": "10:00 AM - 01:00 PM",
          "start_time": "10:00",
          "end_time": "13:00",
          "price": 75000.0,
          "status": "available",
          "status_badge": "Available (First in Line)"
        },
        {
          "alias": "6-11",
          "slot": "6-11",
          "short_label": "6pm-11pm",
          "display": "06:00 PM - 11:00 PM",
          "start_time": "18:00",
          "end_time": "23:00",
          "price": 85000.0,
          "status": "available",
          "status_badge": "Available (First in Line)"
        }
      ],
      "guest_capacity_min": 100,
      "guest_capacity_max": 400,
      "is_active": true
    },
    {
      "id": 22,
      "name": "Grand Royal Lawn",
      "space_type": "lawn",
      "area_sqft": 8000,
      "price": 150000.0,
      "turnaround_buffer_minutes": 30,
      "time_slots": ["1-5", "6-11"],
      "time_slots_formatted": ["1pm-5pm", "6pm-11pm"],
      "shifting_time": "6pm-11pm",
      "shift_time_short": "6pm-11pm",
      "available_shifts": [
        {
          "alias": "1-5",
          "slot": "1-5",
          "short_label": "1pm-5pm",
          "display": "01:00 PM - 05:00 PM",
          "start_time": "13:00",
          "end_time": "17:00",
          "price": 120000.0,
          "status": "available"
        },
        {
          "alias": "6-11",
          "slot": "6-11",
          "short_label": "6pm-11pm",
          "display": "06:00 PM - 11:00 PM",
          "start_time": "18:00",
          "end_time": "23:00",
          "price": 150000.0,
          "status": "available"
        }
      ],
      "guest_capacity_min": 200,
      "guest_capacity_max": 1000,
      "is_active": true
    }
  ]
}
```

---

### 2. Schedule Free Walkthrough & Custom Quote
#### `POST /api/service-providers/venues/schedule-visit/`
**Access:** Public / Guest / Authenticated Buyer

Event hosts select hall(s) (single `space_id` or multiple `space_ids`), event date (`event_date` or multi-day `event_end_date`), shifting time (e.g. `6pm-11pm` or `10-9`), guest count, catering preference, and walkthrough appointment date/time. The system automatically creates a `ServiceBooking` record, enforces interval collision checking, triggers notifications, and returns an instant digital appointment pass.

**Request Payload (Multiple Halls + Multi-Day Event):**
```json
{
  "listing_id": "SRV-LST0510260001",
  "space_ids": [21, 22],
  "event_date": "2026-12-10",
  "event_end_date": "2026-12-12",
  "shifting_time": "6pm-11pm",
  "event_type": "Wedding Reception",
  "guest_count": 450,
  "catering_preference": "veg_non_veg",
  "visit_date": "2026-10-20",
  "visit_time_slot": "04:30 PM",
  "customer_name": "Rohan Verma",
  "customer_mobile": "9988776655",
  "customer_email": "rohan.buyer@example.com",
  "notes": "Interested in stage decoration and catering menu pricing."
}
```

**Field Specifications:**
| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `listing_id` | String | Yes | ID or code of the venue listing (e.g. `SRV-LST0510260001` or `14`). |
| `space_id` | Integer | Optional | Specific single hall/lawn space ID (use for single space booking). |
| `space_ids` | Array[Integer] | Optional | **Multi-Space Booking**: List of space IDs booked together (e.g. `[21, 22]` for Mandap + Lawn). |
| `event_date` | Date (`YYYY-MM-DD`) | Optional | Targeted event date (`eventDate` alias accepted). |
| `event_end_date` | Date (`YYYY-MM-DD`) | Optional | **Multi-Day Events**: Event end date (`eventEndDate` alias accepted). Entire date range is blocked. |
| `shifting_time` | String | Optional | Normalized shifting format (e.g. `10am-1pm`, `6pm-11pm`, `10-9`). |
| `event_type` | String | Optional | Wedding, Reception, Engagement, Birthday, Corporate, etc. |
| `guest_count` | Integer | Optional | Estimated attendees (`guestCount` alias accepted). |
| `catering_preference` | String | Optional | `veg_non_veg`, `pure_veg`, `non_veg`, or `none`. |
| `visit_date` | Date (`YYYY-MM-DD`) | Optional | Date buyer plans to physically visit the venue (`visitDate` alias accepted). |
| `visit_time_slot` | String | Optional | Preferred walkthrough slot (e.g. `11:00 AM`, `04:30 PM`). |
| `customer_name` | String | Optional | Auto-filled if logged in. |
| `customer_mobile` | String | Optional | Auto-filled if logged in. |
| `customer_email` | String | Optional | Auto-filled if logged in. |
| `notes` | String | Optional | Custom requests, decoration needs, catering preferences. |

**Response (`201 Created` — Digital Appointment Pass):**
```json
{
  "success": true,
  "message": "Walkthrough appointment scheduled successfully for 2026-10-20 at 04:30 PM. Your digital appointment pass is ready!",
  "data": {
    "id": 18,
    "booking_id": "SRV0510260001",
    "status": "new",
    "queue": {
      "queue_position": 1,
      "is_waitlisted": false,
      "inquiries_ahead": 0,
      "queue_badge": "First in Line",
      "message": "Primary inquiry (First in line for this date & shift)"
    },
    "venue": {
      "id": 14,
      "listing_id": "SRV-LST0510260001",
      "title": "Mayfair Lagoon Luxury Banquet & Lawn",
      "business_name": "Mayfair Lagoon",
      "venue_tier": "luxury",
      "city": "Bhubaneswar",
      "address": "Jaydev Vihar, Bhubaneswar, Odisha 751013",
      "manager_name": "Ashok Manager",
      "manager_phone": "9876543210",
      "cover_image": "https://citynest.com/media/services/gallery/mayfair_cover.jpg"
    },
    "space": {
      "id": 21,
      "name": "Crystal Ballroom & Grand Royal Lawn",
      "spaces_count": 2,
      "space_names": ["Crystal Ballroom", "Grand Royal Lawn"],
      "spaces": [
        { "id": 21, "name": "Crystal Ballroom", "space_type": "hall", "area_sqft": 4000, "price": 75000.0 },
        { "id": 22, "name": "Grand Royal Lawn", "space_type": "lawn", "area_sqft": 8000, "price": 150000.0 }
      ],
      "total_price": 225000.0,
      "shifting_time": "6pm-11pm"
    },
    "appointment": {
      "visit_date": "2026-10-20",
      "visit_time_slot": "04:30 PM",
      "status": "new",
      "notes": "Interested in stage decoration and catering menu pricing."
    },
    "event": {
      "event_date": "2026-12-10",
      "event_end_date": "2026-12-12",
      "shifting_time": "6pm-11pm",
      "event_type": "Wedding Reception",
      "guest_count": 450,
      "catering_preference": "veg_non_veg",
      "queue_position": 1,
      "is_waitlisted": false
    },
    "customer": {
      "name": "Rohan Verma",
      "mobile": "9988776655",
      "email": "rohan.buyer@example.com"
    },
    "map_link": "https://www.google.com/maps/search/?api=1&query=Mayfair+Lagoon+Luxury+Banquet+%26+Lawn+Jaydev+Vihar+Bhubaneswar",
    "created_at": "2026-10-05T09:50:00.123456Z"
  }
}
```

---

### 3. Buyer My Scheduled Visits & Digital Passes
#### `GET /api/service-providers/buyer/venue-visits/`
**Access:** Authenticated Buyer (`Authorization: Bearer <token>`)

Returns all venue walkthrough appointments scheduled by the logged-in buyer, ordered from most recent to oldest.

**Response (`200 OK`):**
```json
{
  "count": 1,
  "results": [
    {
      "id": 18,
      "booking_id": "SRV0510260001",
      "status": "new",
      "venue": {
        "id": 14,
        "listing_id": "SRV-LST0510260001",
        "title": "Mayfair Lagoon Luxury Banquet & Lawn",
        "manager_name": "Ashok Manager",
        "manager_phone": "9876543210",
        "city": "Bhubaneswar",
        "address": "Jaydev Vihar, Bhubaneswar, Odisha 751013"
      },
      "space": {
        "id": 22,
        "name": "Grand Royal Lawn (Evening)",
        "shifting_time": "6pm-11pm",
        "price": 150000.0
      },
      "appointment": {
        "visit_date": "2026-10-20",
        "visit_time_slot": "04:30 PM",
        "status": "new"
      },
      "event": {
        "event_date": "2026-12-10",
        "shifting_time": "6pm-11pm",
        "event_type": "Wedding Reception",
        "guest_count": 450
      },
      "map_link": "https://www.google.com/maps/search/?api=1&query=Mayfair+Lagoon+Luxury+Banquet+%26+Lawn+Jaydev+Vihar+Bhubaneswar",
      "created_at": "2026-10-05T09:50:00.123456Z"
    }
  ],
  "data": [
    {
      "id": 18,
      "booking_id": "SRV0510260001",
      "status": "new",
      "queue": {
        "queue_position": 1,
        "is_waitlisted": false,
        "inquiries_ahead": 0,
        "queue_badge": "First in Line",
        "message": "Primary inquiry (First in line for this date & shift)"
      },
      "venue": {
        "id": 14,
        "listing_id": "SRV-LST0510260001",
        "title": "Mayfair Lagoon Luxury Banquet & Lawn",
        "manager_name": "Ashok Manager",
        "manager_phone": "9876543210",
        "city": "Bhubaneswar",
        "address": "Jaydev Vihar, Bhubaneswar, Odisha 751013"
      },
      "space": {
        "id": 22,
        "name": "Grand Royal Lawn (Evening)",
        "shifting_time": "6pm-11pm",
        "price": 150000.0
      },
      "appointment": {
        "visit_date": "2026-10-20",
        "visit_time_slot": "04:30 PM",
        "status": "new"
      },
      "event": {
        "event_date": "2026-12-10",
        "shifting_time": "6pm-11pm",
        "event_type": "Wedding Reception",
        "guest_count": 450,
        "queue_position": 1,
        "is_waitlisted": false,
        "inquiries_ahead": 0,
        "demand_status": "standard"
      },
      "map_link": "https://www.google.com/maps/search/?api=1&query=Mayfair+Lagoon+Luxury+Banquet+%26+Lawn+Jaydev+Vihar+Bhubaneswar",
      "created_at": "2026-10-05T09:50:00.123456Z"
    }
  ]
}
```

---

### 4. Advanced Shift Collision, Buffers & Priority Waitlist (Option C)

The system now enforces intelligent **interval-based scheduling** with **cleaning buffers**, **multi-space reservations**, **multi-day events**, and **overnight shifts**:

1. **Interval-Based Overlap Detection (Not Just String Matching)**:
   - Evaluates real start and end datetimes on the clock.
   - Example: Shift `10-9` (10:00 AM to 9:00 PM) will collide with Shift `6-11` (6:00 PM to 11:00 PM) on the same date and space because both occupy the venue from 6:00 PM to 9:00 PM.
   - If a confirmed booking exists for `10-9`, any attempt to book `6-11` is blocked with `HTTP 400 Bad Request`.

2. **Turnaround Buffer Awareness (Default 30 Minutes)**:
   - Configurable per space via `turnaround_buffer_minutes` (default: 30 minutes).
   - Prevents consecutive shifts from clashing without cleaning/decor teardown time.
   - Example: Event 1 runs `10am-4pm` (ends 16:00, reserved until 16:30 with 30-min buffer).
     - Event 2 starting at `4:00 PM` (`4pm-11pm`) collides with the buffer and is blocked.
     - Event 3 starting at `5:00 PM` (`5pm-11pm`) is allowed (17:00 > 16:30).

3. **Multi-Space / Entire Venue Bookings in Single Request**:
   - Buyers can book multiple spaces (e.g. "Main Mandap" + "Open Lawn") in a single request by passing `space_ids: [1, 2]`.
   - The digital booking pass returns all booked spaces in `space.spaces` and `space.space_names`.
   - Collision validation verifies that **all** selected spaces are free for the requested shift timing.

4. **Multi-Day Event Support**:
   - Pass `event_end_date` / `eventEndDate` alongside `event_date` (e.g. `event_date: "2026-12-10"`, `event_end_date: "2026-12-12"` for a 3-day wedding).
   - The entire date window `[event_date, event_end_date]` is blocked across all intermediate days. Any booking attempting to reserve that space on `2026-12-11` is immediately caught and blocked.

5. **Overnight / Midnight Muhurat Shifts**:
   - Indian weddings and auspicious muhurat rituals often cross midnight (e.g. `10pm-4am`, `22:00-04:00`).
   - The system automatically detects when `end_time <= start_time`, sets `is_overnight: true`, and advances `end_datetime` to the next calendar morning.
   - This prevents false collisions on the booking date while correctly protecting the next morning's turnaround buffer.

6. **Automatic Queue Position & Priority Waitlist**:
   - **Buyer A** (First in line): Assigned `queue_position: 1`, `is_waitlisted: false`, badge: `"First in Line"`.
   - **Buyer B** (Second in line): Assigned `queue_position: 2`, `is_waitlisted: true`, `inquiries_ahead: 1`, badge: `"Waitlist #1"`.
   - Both receive digital passes showing their exact queue position and a transparent notification.

7. **Live Slot Availability & Demand API**:
   - Call `GET /api/service-providers/venues/<id>/spaces/?event_date=2026-12-10`.
   - Evaluates interval collisions, buffers, multi-day bookings, and overnight shifts live:
     - `"available"`: 0 inquiries ahead. (Shows: *"Available (First in Line)"*).
     - `"waitlist"`: 1+ inquiries ahead. (Shows: *"🔥 High Demand (1 inquiry ahead - Join Waitlist #1)"*).
     - `"booked"`: Confirmed booking exists. (Shift is locked / disabled).

---

## ⭐ Ratings & Reviews System (Verified Service Consumers)

The Ratings & Reviews engine allows genuine consumers to review any service provider they have hired and completed work with.

### 1. Consumer Eligibility Rules
1. **Authenticated Users Only**: Reviewer must be logged in with a valid account token.
2. **Eligible User Roles**:
   - `BUYER`: Home buyers, tenants, everyday clients booking home interior, renovations, venues, pest control, moving.
   - `OWNER`: Property owners/landlords booking repairs, painting, plumbing, civil work before listing or renting out.
   - `BUILDER`: Real estate developers hiring trade contractors, architects, or MEP teams.
   - `BUILDER_AGENT`: Sales agents and brokers hiring maintenance, staging, and cleaning partners.
   - `SERVICE_PROVIDER`: Partner providers who cross-hired or sub-contracted this service provider.
   - **Past Guests**: Unregistered users who booked as a guest and later registered/logged in with the same mobile or email.
3. **Strictly Excluded Roles**:
   - `CITY_NEST_AGENT`: Internal platform staff / field agents (cannot post reviews).
   - `ADMIN`: Administrators (have moderation controls, but do not post fake reviews).
4. **Strict Self-Review Guard**:
   - Service providers cannot review their own profile (`request.user != provider.user`). Attempts return `400 Bad Request`.
5. **Verified Service Booking Gate**:
   - Customer must have a confirmed or completed `ServiceBooking` (`status == "completed"` or `"confirmed"`).
   - Exactly one review is permitted per booking record (`OneToOneField`).

---

### 2. Submit a Review
#### `POST /api/service-providers/<id_or_user_id>/reviews/`
**Headers**: `Authorization: Bearer <user_token>`

**Request Payload:**
```json
{
  "bookingId": "SRV1410260001",
  "rating": 5.0,
  "qualityRating": 5,
  "punctualityRating": 5,
  "pricingRating": 4,
  "title": "Stunning Mandap Setup & Flawless Execution!",
  "comment": "The decoration was breathtaking and completed 2 hours ahead of schedule. Highly recommended!",
  "images": [
    "https://example.com/uploads/mandap_stage.jpg",
    "https://example.com/uploads/mandap_entry.jpg"
  ]
}
```

**Response (`201 Created`):**
```json
{
  "success": true,
  "message": "Thank you! Your 5.0★ review for Shree Mandap & Events has been published.",
  "data": {
    "id": 1,
    "providerId": 12,
    "providerName": "Shree Mandap & Events",
    "customerId": 85,
    "customerName": "Anita Sharma",
    "customerRole": "BUYER",
    "bookingId": "SRV1410260001",
    "venueSpaceId": 4,
    "venueSpaceName": "Grand Royal Mandap",
    "serviceListingId": 9,
    "category": "venue_rental",
    "subcategory": "mandap",
    "service_type": "Mandap Booking",
    "rating": "5.0",
    "qualityRating": 5,
    "punctualityRating": 5,
    "pricingRating": 4,
    "title": "Stunning Mandap Setup & Flawless Execution!",
    "comment": "The decoration was breathtaking and completed 2 hours ahead of schedule. Highly recommended!",
    "images": [
      "https://example.com/uploads/mandap_stage.jpg",
      "https://example.com/uploads/mandap_entry.jpg"
    ],
    "isVerifiedConsumer": true,
    "isApproved": true,
    "providerReply": "",
    "providerRepliedAt": null,
    "createdAt": "2026-10-14T15:20:00Z"
  }
}
```

---

### 3. List Provider Reviews & Analytics Breakdown
#### `GET /api/service-providers/<id_or_user_id>/reviews/`
**Access**: Public

#### Query Parameters:
* `?category=venue_rental` — Filter by primary category.
* `?subcategory=mandap` — Filter by subcategory (`mandap`, `banquet`, `convention`, `party_hall`, `open_lawn`, `plumbing`, `termite_control`, etc.).
* `?service_type=Plumbing Service` — Filter by service title.
* `?rating=5` or `?min_rating=4.0` — Filter by star rating.
* `?sort=newest` (default) | `?sort=highest` | `?sort=lowest`.

**Response (`200 OK`):**
```json
{
  "count": 25,
  "summary": {
    "averageRating": 4.85,
    "totalReviews": 25,
    "ratingBreakdown": {
      "5": 20,
      "4": 4,
      "3": 1,
      "2": 0,
      "1": 0
    },
    "subcategoryBreakdown": {
      "mandap": {
        "averageRating": 4.92,
        "totalReviews": 15
      },
      "banquet": {
        "averageRating": 4.75,
        "totalReviews": 10
      }
    }
  },
  "results": [ ... ]
}
```

---

### 4. Customer Manage Own Reviews & 30-Day Edit Window
* `GET /api/service-providers/reviews/my/` — List all reviews submitted by the logged-in customer.
* `GET /api/service-providers/reviews/<id>/` — View review details.
* `PATCH /api/service-providers/reviews/<id>/` — Edit rating or comment:
  - **30-Day Window Enforcement**: Reviews can only be edited within 30 days of posting (returns `400 Bad Request` afterwards; Admins have bypass).
  - Automatically sets `isEdited: true` and records `editedAt` timestamp for audit integrity.
  - Automatically recalculates provider profile average rating.
* `DELETE /api/service-providers/reviews/<id>/` — Delete review (recalculates provider rating).

---

### 5. Service Booking Completion (Host Gatekeeping Mitigation)
#### `POST /api/service-providers/bookings/<id_or_booking_id>/complete/`
**Headers**: `Authorization: Bearer <customer_or_provider_token>`
Allows either the customer or the provider to mark a service booking as `COMPLETED`, preventing providers from holding completed bookings hostage to avoid negative feedback, and immediately enabling verified customer review submission.

**Response (`200 OK`):**
```json
{
  "success": true,
  "message": "Service booking marked as completed.",
  "data": {
    "booking_id": "SB-202610-0012",
    "status": "completed",
    "customer_name": "Anita Buyer"
  }
}
```
*(Automatically triggers an automated in-app review prompt notification to the customer).*

---

### 6. Service Provider Reply to Review
#### `POST /api/service-providers/reviews/<id>/reply/`
**Headers**: `Authorization: Bearer <provider_owner_token>`

**Request Payload:**
```json
{
  "reply": "Thank you so much for your kind words Anita! It was an honor hosting your family celebration."
}
```

---

### 7. Service Provider Dispute & Flagging Workflow
#### `POST /api/service-providers/reviews/<id>/dispute/`
**Headers**: `Authorization: Bearer <provider_owner_token>`
Allows the provider to formally challenge fraudulent, abusive, or fake reviews.

**Request Payload:**
```json
{
  "reason": "fake_customer",
  "details": "Client cancelled their booking 3 weeks before the event date and never utilized our venue."
}
```
*Valid reasons*: `inappropriate_language`, `fake_customer`, `extortion_or_blackmail`, `unrelated_service`, `other`.

**Response (`200 OK`):**
```json
{
  "success": true,
  "message": "Review dispute submitted successfully. Platform administrators will review your claim.",
  "data": {
    "id": 1,
    "isDisputed": true,
    "disputeStatus": "pending",
    "disputeReason": "fake_customer",
    "disputeDetails": "Client cancelled their booking...",
    "disputedAt": "2026-10-14T15:40:00Z"
  }
}
```

---

### 8. Admin Review Moderation & Dispute Resolution
* `GET /api/service-providers/admin/reviews/?disputed=true&dispute_status=pending` — List disputed or unapproved reviews.
* `POST /api/service-providers/admin/reviews/<id>/moderate/` — Resolve dispute or moderate visibility:
  - **Uphold Dispute** (hides review, sets status to `upheld`, and recalculates provider rating):
    ```json
    {
      "action": "uphold_dispute"
    }
    ```
  - **Dismiss Dispute** (leaves review public, sets status to `dismissed`):
    ```json
    {
      "action": "dismiss_dispute"
    }
    ```
  - **Manual Visibility Toggle**:
    ```json
    {
      "is_approved": false
    }
    ```

---

### 9. Bayesian Damped Ranking & Cold-Start Behavior
* **Cold-Start Standard**: Unreviewed providers start with `rating = 0.00` and `reviews_count = 0` (no misleading placeholder numbers).
* **Bayesian Weighted Rating**: Exposes `weighted_rating` / `weightedRating` calculated using prior platform mean `C = 4.0` and minimum vote dampener `m = 3`:
  $$\text{Weighted Score} = \frac{v}{v + m} \times R + \frac{m}{v + m} \times C$$
* **Directory Sorting**:
  `GET /api/service-providers/public/?sort=recommended` or `?sort=highest` orders providers by verified star performance and Bayesian confidence.

---

### 10. Signals, Push Notifications (FCM) & Webhooks

The review and booking lifecycle automatically dispatches multi-channel notifications (In-App Inbox bell icon + FCM Mobile Push + Outbound Webhooks) managed via Celery `send_sp_notification_task`:

1. **New Customer Review (`service_provider_new_review`)**:
   - **Trigger**: Customer publishes review via `POST /api/service-providers/<id>/reviews/`.
   - **Recipient**: Provider account owner.
   - **Payload**:
     ```json
     {
       "notification_type": "service_provider_new_review",
       "review_id": 1,
       "provider_id": 12,
       "customer_id": 85,
       "customer_name": "Anita Sharma",
       "rating": 5.0,
       "category": "venue_rental",
       "subcategory": "mandap",
       "service_type": "Mandap Booking",
       "title": "Stunning Mandap Setup!",
       "message": "Anita Sharma gave you a 5.0★ review for mandap: \"Stunning Mandap Setup!\""
     }
     ```

2. **Provider Reply Posted (`service_provider_review_reply`)**:
   - **Trigger**: Provider posts public response via `POST /api/service-providers/reviews/<id>/reply/`.
   - **Recipient**: Reviewer (Customer).
   - **Payload**:
     ```json
     {
       "notification_type": "service_provider_review_reply",
       "review_id": 1,
       "provider_id": 12,
       "provider_name": "Shree Mandap & Events",
       "reply": "Thank you so much Anita! It was an honor hosting your family celebration.",
       "message": "Shree Mandap & Events responded: \"Thank you so much Anita!...\""
     }
     ```

3. **Provider Review Dispute (`service_provider_review_dispute`)**:
   - **Trigger**: Provider flags unfair review via `POST /api/service-providers/reviews/<id>/dispute/`.
   - **Recipient**: All active CityNest administrators.
   - **Payload**:
     ```json
     {
       "notification_type": "service_provider_review_dispute",
       "review_id": 1,
       "provider_id": 12,
       "provider_name": "Shree Mandap & Events",
       "dispute_reason": "fake_customer",
       "dispute_details": "Client cancelled their booking and never utilized our venue.",
       "dispute_status": "pending",
       "message": "Shree Mandap & Events disputed a 1.0★ review by Anita Sharma. Reason: fake_customer."
     }
     ```

4. **Service Booking Completed Review Prompt (`service_booking_completed_review_prompt`)**:
   - **Trigger**: Booking status transitions to `COMPLETED` (via `POST /api/service-providers/bookings/<id>/complete/` or provider update).
   - **Recipient**: Customer who booked the service.
   - **Payload**:
     ```json
     {
       "notification_type": "service_booking_completed_review_prompt",
       "booking_id": "SB-202610-0012",
       "provider_id": 12,
       "provider_name": "Shree Mandap & Events",
       "service_type": "Mandap Booking",
       "action_url": "/services/reviews/new?booking_id=SB-202610-0012",
       "message": "Your service booking for Mandap Booking has been marked completed. Share your feedback and rate your experience!"
     }
     ```






---

## 📝 Post-Approval Service Listing Edit & Moderation Pipeline

### Overview
Once a service listing is approved by an administrator (`status = "approved"`) or published live (`status = "active"`), direct `PUT`/`PATCH` edits by the service provider are locked (`403 LOCKED_AFTER_APPROVAL`) to prevent unmoderated changes to public or approved listings.

Instead, providers submit **Edit Requests** subject to a **1-per-publication-cycle quota**:
- **Zero Downtime**: Live listings stay published (`is_active: true`) while edits await Admin review.
- **1-per-Cycle Quota (`EDIT_QUOTA_EXCEEDED`)**: Each publication/renewal/admin-reset cycle (`created_at >= max(approved_at, renewed_at, edit_quota_reset_at, created_at)`) allows 1 finalized (`approved` or `rejected`) edit request. Calling `extend-approval/` preserves `approved_at` so the quota cannot be bypassed.
- **Side-by-Side Diff Review**: Administrators view current vs proposed values along with `change_id` (`SRV-CHG-xxxxx`), staged cover/gallery photos, and hall space changes.
- **Admin Options**: **`approve`/`accept`** (merges changes into live listing atomically), **`needs_revision`** (returns `revision_notes` for provider updates without consuming quota), **`reject`** (with mandatory `admin_remarks`), and **`reset_quota`** (or direct **`POST /admin/service-listings/<id>/reset-edit-quota/`**) to unlock an extra edit without wiping audit history.

---

### 1. Check Eligibility & Submit / Update / Cancel an Edit Request
- `GET /api/service-providers/service-listings/<identifier>/edit-request/` (or `/venues/.../edit-request/`) returns `can_submit_edit_request`, `can_update_pending_edit`, `has_pending_edit_request`, `has_needs_revision_edit_request`, `has_used_edit_request`, and full `results`.
- `POST /api/service-providers/service-listings/<identifier>/edit-request/cancel/` (or `/edit-requests/<request_id>/cancel/`) cancels an in-flight (`pending` or `needs_revision`) request without consuming cycle quota.

#### `POST /api/service-providers/service-listings/<identifier>/request-edit/` *(or `/edit-request/`)*
*(Also supported via `/venues/<identifier>/edit-request/` or `PATCH /service-listings/<identifier>/` with `{"request_edit": true}`)*

**Request Payload:**
```json
{
  "provider_notes": "Updated seasonal discount price and adjusted opening hours.",
  "price_starting": "750.00",
  "price_unit": "per visit",
  "business_start_time": "08:30:00",
  "business_end_time": "20:00:00",
  "description": "Professional pest control services with 100% eco-friendly chemicals and warranty."
}
```

**Response (201 Created — or 200 OK when updating an in-flight `pending` / `needs_revision` request):**
```json
{
  "status": "success",
  "message": "Edit request for listing SRV-LST-0511260001 submitted successfully. Your listing remains active while admin reviews your changes.",
  "data": {
    "id": 1,
    "change_id": "SRV-CHG-00001",
    "listing_id": "SRV-LST-0511260001",
    "listing_title": "Professional Pest Control in Bhubaneswar",
    "provider_id": 12,
    "provider_business_name": "EcoClean Services",
    "requested_changes": {
      "price_starting": "750.00",
      "price_unit": "per visit",
      "business_start_time": "08:30:00",
      "business_end_time": "20:00:00",
      "description": "Professional pest control services with 100% eco-friendly chemicals and warranty."
    },
    "proposed_business_image": null,
    "provider_notes": "Updated seasonal discount price and adjusted opening hours.",
    "status": "pending",
    "status_display": "Pending Admin Review",
    "admin_remarks": "",
    "revision_notes": "",
    "reviewed_by": null,
    "reviewed_by_name": null,
    "reviewed_at": null,
    "differences": {
      "price_starting": {
        "current": "500.00",
        "proposed": "750.00"
      },
      "business_start_time": {
        "current": "09:00:00",
        "proposed": "08:30:00"
      }
    },
    "created_at": "2026-11-05T14:45:00Z",
    "updated_at": "2026-11-05T14:45:00Z"
  }
}
```

---

### Advanced Edit Request Capabilities & Safety Controls

#### A. Venue Spaces / Hall Inventory Staging (`spaces`, `deleted_space_ids`)
Venue listings can stage updates to existing spaces or propose new halls (validated upfront for non-negative prices/sqft and capacity ranges):
```json
{
  "provider_notes": "Added new banquet hall and adjusted lawn price",
  "spaces": [
    {
      "id": 5,
      "price": "35000.00",
      "area_sqft": 4000
    },
    {
      "name": "Emerald Lawn",
      "space_type": "lawn",
      "price": "45000.00",
      "area_sqft": 6000,
      "guest_capacity_min": 100,
      "guest_capacity_max": 800
    }
  ],
  "deleted_space_ids": [2]
}
```

#### B. Secondary Gallery Photos Staging & Cleanup
Providers can upload new gallery images via `multipart/form-data` using `gallery_images`, specify `deleted_gallery_image_ids` to remove live photos upon approval, or pass `clear_staged_gallery_images: true` / `deleted_staged_gallery_image_ids: [...]` when revising an in-flight `needs_revision` edit request.

#### C. Category & Duplicate City Guardrails
`provider_type` cannot be mutated via edit requests (`400 Bad Request`). Proposing a `city` change that would collide with another active/pending listing in the same category is also rejected (`400 DUPLICATE_LISTING`) on approval.

#### D. Conflict Detection (409 Conflict & `force: true`)
If the live listing was modified after an in-flight edit request was last updated, admin approval returns `HTTP 409 CONFLICT` with `code: "EDIT_CONFLICT"`. Pass `"force": true` in the approval payload to confirm applying changes.

#### E. Partial / Modified Approval (`approved_changes`)
Admins can supply an `approved_changes` object to selectively approve or modify fields before applying them (persisted cleanly into `requested_changes` audit history):
```json
{
  "action": "approve",
  "admin_remarks": "Adjusted price starting to category minimum of ₹550.",
  "approved_changes": {
    "title": "Provider Title",
    "price_starting": "550.00"
  }
}
```

#### F. Multi-Channel Notifications
Approvals, rejections, revision requests, and quota resets dispatch **In-App Inbox**, **FCM Push**, **Webhook**, and **Email** notifications to the partner.

---

### 2. Admin Reviews, Requests Revision, Rejects, or Resets Quota
#### `POST /api/service-providers/admin/service-listings/edit-requests/<request_id>/review/` *(alias: `.../action/`)*
*(Admins can also reset quota directly from a listing via `POST /api/service-providers/admin/service-listings/<listing_id>/reset-edit-quota/`)*

#### Option A: Approve Changes
**Request Payload:**
```json
{
  "action": "approve",
  "admin_remarks": "Pricing verified against standard category rates."
}
```

#### Option B: Reject Changes *(mandatory `admin_remarks`)*
**Request Payload:**
```json
{
  "action": "reject",
  "admin_remarks": "Proposed price starting is below minimum threshold for this category."
}
```

#### Option C: Request Revisions on Edit Request (`needs_revision`, *mandatory `revision_notes`*)
**Request Payload:**
```json
{
  "action": "needs_revision",
  "revision_notes": "Please specify warranty duration in the description before approval."
}
```

#### Option D: Reset Edit Request Quota (`reset_quota`)
**Request Payload:**
```json
{
  "action": "reset_quota",
  "admin_remarks": "Support approved an additional edit in this billing cycle."
}
```
> **Note:** Resetting quota while an in-flight edit request is `pending` or `needs_revision` marks it `cancelled` cleanly without sending a conflicting cancellation notification; resetting an already finalized request keeps its historical `approved`/`rejected` audit record intact.


---

## 📢 Service Provider Advertise With Us & Guaranteed Calendar Slot Booking

Service Providers (Venues, Caterers, Decorators, Photographers, Contractors, etc.) can promote their business, services, and brand across CityNest using dedicated promotional hero banners with **Guaranteed Calendar Slot Booking**, upfront plan selection, locked payment checkout, and zero-downtime post-approval staging edit requests.

Both `/api/service-providers/advertise/...` and `/api/service-provider/advertise/...` (singular alias) routes are supported with identical behavior.

### Endpoints Overview

| Method | Endpoint | Role / Access | Description |
|---|---|---|---|
| `GET` | `/api/service-providers/advertise/plans/` | Public / Provider | Browse active advertising packages (`POST_PLAN`) for Service Providers |
| `GET` | `/api/service-providers/advertise/calendar-availability/` | Public / Provider | Check daily banner slot vacancies, active holds & continuous multi-day availability |
| `POST` | `/api/advertise/checkout-hold/` | Authenticated Provider | Temporarily lock dates for 15 minutes before checkout |
| `POST` | `/api/service-providers/advertise/` | Service Provider | Submit advertising request with upfront `planId`, calendar start date, and creative media |
| `GET` | `/api/service-providers/advertise/<id>/` | Provider / Admin | Retrieve individual ad request details and live metrics |
| `PATCH` | `/api/service-providers/advertise/<id>/` | Service Provider | Directly edit draft details before Admin approval |
| `POST` | `/api/service-providers/advertise/<id>/media/` | Service Provider | Upload promotional banner images, brochures, and creative assets |
| `GET` | `/api/service-providers/advertise/<id>/payment-page/` | Service Provider | Post-approval checkout page (locked plan, quota check, 48-hr countdown timer) |
| `GET` | `/api/service-providers/advertise/<id>/pay/` | Service Provider | Clean alias for the payment page |
| `POST` | `/api/service-providers/advertise/<id>/select-plan/` | Service Provider | Activate plan via active subscription quota (₹0) or initiate 15-min hold checkout |
| `POST` | `/api/service-providers/advertise/<id>/verify-payment/` | Service Provider | Verify Razorpay payment and auto-schedule/activate live banner |
| `POST` | `/api/service-providers/advertise/<id>/resubmit/` | Service Provider | Resubmit ad back to moderation queue after Admin requested revisions |
| `POST` | `/api/service-providers/advertise/<id>/cancel/` | Service Provider | Self-cancel waitlisted, revised, or running ad request |
| `GET` | `/api/service-providers/advertise/<id>/edit-request/` | Service Provider | Check eligibility and inspect active/pending post-approval staging edit request |
| `POST` | `/api/service-providers/advertise/<id>/edit-request/` | Service Provider | Submit zero-downtime staging edit request for live/approved banner |
| `POST` | `/api/service-providers/advertise/<id>/edit-request/cancel/` | Service Provider | Self-cancel pending staging edit request (restoring the 1-lifetime edit quota) |
| `POST` | `/api/listings/admin/edit-requests/<change_id>/action/` | Admin | Review edit request (`APPROVE`, `REJECT`, `REQUEST_REVISION`, or `RESET_QUOTA`) |

---

### Step 1: Upfront Ad Submission (Form + Plan + Calendar Slot)

Service Providers can advertise either:
1. A specific approved service/venue listing via `serviceListingId`.
2. Standalone firm branding: If `serviceListingId` is omitted, defaults to the provider's registered business profile (`service_provider_profile`).

**Request Payload (`POST /api/service-providers/advertise/`):**
```json
{
  "post_type": "Service Promo",
  "serviceListingId": "SRV-VEN-0042",
  "planId": 14,
  "title": "Grand Royal Palace — 20% Off Wedding Bookings",
  "description": "Book luxury banquet halls with complimentary catering consultation.",
  "city": "Bhubaneswar",
  "locality": "Patia",
  "publication_date": "2026-12-01",
  "durationDays": 15
}
```

---

### Step 2: Admin Moderation & Price Overrides

Admin reviews the ad request alongside the selected plan in the moderation queue (`PATCH /api/listings/admin/property-requests/<id>/status/`):
- **`APPROVE` (Standard)**: Locks the chosen plan and price; starts 48-hour approval payment validity window (`approval_expires_at = now() + 48 hrs`).
- **`APPROVE` with `override_price`**: Admin offers a custom promotional discount (e.g. ₹1,499 instead of ₹1,999 with `override_reason: "Festival seasonal offer"`).
- **`REQUEST_REVISION`**: Draft is unlocked; provider can edit fields directly and call `POST .../resubmit/`.
- **`REJECT`**: Ad is rejected with explanatory note.

---

### Step 3: Payment Checkout & Calendar Slot Publishing

Provider opens `GET /api/service-providers/advertise/<id>/payment-page/` (or `/pay/`):
- **Plan is Strictly Locked**: Selected plan cannot be changed or downgraded (`can_change_plan: false`).
- **Discount Display**: If overridden by Admin, shows original price crossed out alongside discounted payable price (~₹1,999~ **₹1,499**).
- **Three Checkout Scenarios**:
  1. **Upfront Free Plan (`price = 0` / Free Package)**:
     - Free advertising plans activate at **₹0** without deducting any active subscription ad quota!
     - Marked with `payment_status: "not_required"`, `amount_paid: 0.0`.
     - Preserves the provider's subscription package balance for premium campaigns.
  2. **Active Subscription Quota (`has_quota = True` for Paid Plan)**:
     - System evaluates `get_service_provider_remaining_slots(user)`.
     - Displays `amount_due: 0.0`, `requires_payment: false`, `is_covered_by_subscription: true`.
     - 1-Click activation via `POST .../select-plan/` deducts 1 slot from subscription quota and schedules banner immediately without Razorpay!
  3. **Paid Checkout via Razorpay (`has_quota = False`)**:
     - Acquires 15-minute checkout hold on the calendar slot (`POST /checkout-hold/`).
     - Completes payment and verifies signature via `POST .../verify-payment/`.
- **Calendar Publishing**:
  - `start_date = publication_date`, `end_date = start_date + duration_days - 1`.
  - If `start_date <= Today`: Banner goes **LIVE immediately** on homepage hero slider (`queue_status = ACTIVE`).
  - If `start_date > Today`: Marked as **QUEUED** and rotates live on the scheduled start date.
  - Clicks redirect to `/services/venues/{listing_id}` (Venues), `/services/{type}/{listing_id}` (Services), or `/services/providers/{id}` (Standalone).

---

### Step 4: Zero-Downtime Staging Edit Requests & Reset Quota

Once an ad is approved and live on the homepage calendar, direct editing is locked (`locked_for_edit = true`). Providers use the Staging Edit Request workflow:

1. **Submit Proposed Changes (`POST /api/service-providers/advertise/<id>/edit-request/`)**:
   - Allows proposing updates to `title`, `description`, `publication_date`, and banner artwork.
   - Core system fields (`plan`, `plan_id`, `price`, `service_listing`, `user`) are strictly protected from modification.
   - **Zero Downtime**: The live banner continues rotating normally on the homepage while proposed changes are reviewed.
   - Consumes the provider's **1-lifetime edit quota** for this ad.
2. **Withdraw Pending Edit (`POST /api/service-providers/advertise/<id>/edit-request/cancel/`)**:
   - Provider can cancel a pending edit request before Admin reviews it.
   - Status changes to `CANCELLED` and **immediately restores the 1-lifetime edit quota**.
3. **Admin Diff Review & Actions (`POST /api/listings/admin/edit-requests/<change_id>/action/`)**:
   - **`APPROVE`**: Merges changes atomically and updates `BannerCampaign` in real time (recalculating `end_date = start_date + duration_days - 1` if dates shifted).
   - **`REJECT`**: Discards proposed changes; live banner continues untouched.
   - **`REQUEST_REVISION`**: Requests adjustments on the proposed draft.
   - **`RESET_QUOTA`**: Admin restores the provider's 1-lifetime edit quota, allowing them to submit a brand new edit request whenever needed:
     ```json
     {
       "action": "RESET_QUOTA",
       "reason": "Customer service quota reset for festival promotion update."
     }
     ```

---

### Step 5: Listing Lifecycle Sync & In-App Alerts (Auto-Pause / Resume)

Active advertising banners are deeply linked to the underlying Service Listing and Provider Profile:

| Lifecycle Trigger | Signal Action on Banner | In-App Alert Dispatched |
|---|---|---|
| **Listing Deactivated / Inactive** (`is_active=False` or `status='inactive'`) | Campaign set to `PAUSED` & `is_active=False` | `Ad Campaign Paused: <Title> ⏸️` ("paused because it is inactive") |
| **Listing Expired or Rejected** (`status in ['expired', 'rejected']`) | Campaign set to `PAUSED` & `is_active=False` | `Ad Campaign Paused: <Title> ⏸️` ("paused because status is ...") |
| **Listing Reactivated & Approved** (`is_active=True` & `status='active'`) | Resumes rotation (`ACTIVE` or `QUEUED` if capacity full) | `Ad Campaign Resumed: <Title> ▶️` ("resumed rotation on platform") |
| **Listing Deleted** (`pre_delete`) | Linked banners paused before FK deletion | `Ad Campaign Paused: <Title> ⏸️` ("paused because listing was deleted") |
| **Provider Profile Deactivated** (`profile.is_active=False`) | All running campaigns paused | `Ad Campaign Paused: Profile Deactivated ⏸️` |
| **Provider Profile Reactivated** (`profile.is_active=True`) | Resumes paused campaigns (guarding against inactive listings) | `Ad Campaign Resumed: Profile Active ▶️` |

---

### Step 6: In-App Notifications & Action URL Resolution Matrix

All notifications generated across the Service Provider Advertising lifecycle automatically route to dedicated Service Provider frontend routes:

| Event | Notification Title | Action URL | Recipient |
|---|---|---|---|
| **Ad Request Submitted** | New Ad Post Request Submitted | `/admin/advertise/{request_id}` | Platform Admins (Broadcast) |
| **Ad Request Submitted** (Ack) | Advertisement {request_id} Submitted 📋 | `/service-providers/advertise/{request_id}` | Service Provider |
| **Ad Approved (Payment Pending)** | Advertisement Approved! 🎉 | `/service-providers/advertise/{request_id}/payment` | Service Provider |
| **Ad Approved (Free/Confirmed)** | Advertisement Approved & Confirmed! 🚀 | `/service-providers/advertise/{request_id}` | Service Provider |
| **Ad Revisions Requested** | Changes Requested on Your Advertisement | `/service-providers/advertise/{request_id}/edit` | Service Provider |
| **Ad Request Rejected** | Advertisement Request Rejected | `/service-providers/advertise/{request_id}` | Service Provider |
| **Banner Campaign Live** | Your Ad is Now LIVE! 🎉 | `/service-providers/advertise/{request_id}` | Service Provider |
| **Edit Request Submitted** | Edit Request Submitted 📋 | `/service-providers/advertise/{request_id}` | Service Provider |
| **Edit Request Approved** | Proposed Edits Approved! 🚀 | `/service-providers/advertise/{request_id}` | Service Provider |
| **Edit Request Rejected** | Proposed Edits Declined | `/service-providers/advertise/{request_id}` | Service Provider |
| **Edit Request Revision** | Action Required: Proposed Edits | `/service-providers/advertise/{request_id}/edit-request` | Service Provider |
| **Edit Quota Restored** | Edit Request Eligibility Restored ✨ | `/service-providers/advertise/{request_id}/edit-request` | Service Provider |

