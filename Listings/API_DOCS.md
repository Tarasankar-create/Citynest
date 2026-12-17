# 🏡 CityNest — Listings App API Documentation

The **`Listings`** app provides end-to-end property lifecycle management, multi-step draft persistence, role-wise listing specifications, media/document uploads, field agent on-site verification, public search, and admin moderation for **Owners, Agents/Brokers, Builders, Admins, and Buyers**.

---

## 🚀 Base URL Paths
- `/api/listings/` — Core listings, drafts, search, and admin routes
- `/api/owner/` — Owner-facing listing aliases
- `/api/builder-agent/` — Dedicated Builder Agent & Commercial Broker Portal (properties, projects, quota, dashboard)
- `/api/agent/` — Dedicated City Nest Field Agent Portal (on-site inspection task list, checklists, owner OTP)

---

## 📑 Summary of Endpoints

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/listings/public/` | Public | Multi-facet property search with 12+ filters & ordering |
| `GET` | `/api/listings/public/<listing_id>/` | Public | Detailed public property specs, photo gallery & agent contact |
| `GET` | `/api/listings/draft/` | Authenticated | Retrieve in-progress multi-step listing draft |
| `POST` | `/api/listings/draft/` | Authenticated | Save or update in-progress listing draft (Steps 1–5/7) |
| `DELETE` | `/api/listings/draft/` | Authenticated | Clear current listing draft |
| `GET` | `/api/listings/properties/eligibility/` | Authenticated | Check posting eligibility, active subscription quota, and available plans (`requires_plan_selection`) |
| `GET` | `/api/listings/properties/check-subscription/` | Authenticated | Alias: check listing quota and active subscription status |
| `GET` | `/api/listings/properties/` | Authenticated | List user's properties (or all properties for Admin) |
| `POST` | `/api/listings/properties/` | Creator Roles | Create property listing with plan selection or active quota coverage |
| `GET` | `/api/listings/properties/<listing_id>/` | Authenticated | View full property listing with internal fields |
| `PUT/PATCH` | `/api/listings/properties/<listing_id>/` | Owner / Agent / Admin | Update listing specifications, media, or pricing |
| `DELETE` | `/api/listings/properties/<listing_id>/` | Owner / Agent / Admin | Soft-delete / remove property listing |
| `POST` | `/api/listings/properties/<listing_id>/mark-sold/` | Owner / Creator / Admin | Convenience endpoint: transition property availability status to `sold` |
| `POST` | `/api/listings/properties/<listing_id>/mark-rented/` | Owner / Creator / Admin | Convenience endpoint: transition property availability status to `rented` |
| `POST` | `/api/listings/properties/<listing_id>/mark-available/` | Owner / Creator / Admin | Convenience endpoint: transition property availability status back to `available` |
| `POST` | `/api/listings/properties/<listing_id>/reapply-approval/` | Owner / Creator | Re-apply for admin approval if previous approval expired without payment |
| `POST` | `/api/listings/properties/<listing_id>/extend-approval/` | Owner / Creator / Admin | Extend approval validity window by admin configured days |
| `DELETE` | `/api/listings/properties/media/<media_id>/` | Owner / Agent / Admin | Remove single photo from gallery |
| `GET` | `/api/listings/properties/<listing_id>/payment-page/` | Owner / Creator | View post-approval payment checkout page with locked selected plan (0% GST, no plan change) |
| `POST` | `/api/listings/properties/<listing_id>/activate-plan/` | Owner / Creator | Select plan (Free Trial or Paid) for admin-approved listing |
| `POST` | `/api/listings/properties/<listing_id>/verify-plan-payment/` | Owner / Creator | Verify Razorpay payment signature and publish listing |
| `POST` | `/api/listings/properties/<listing_id>/renew/` | Owner / Creator | Renew active/expiring listing using pack slot or Razorpay |
| `POST` | `/api/listings/properties/<listing_id>/verify-renewal/` | Owner / Creator | Verify Razorpay payment signature to extend listing duration |
| `GET/PATCH` | `/api/listings/admin/lifecycle-config/` | Admin Only | View or update dynamic listing lifecycle, trial limits, & reminder policies |
| `GET` | `/api/listings/agent/properties/` | Field Agent | List properties assigned to logged-in agent for verification |
| `GET` | `/api/listings/agent/properties/<listing_id>/` | Field Agent | View assigned verification property details |
| `POST` | `/api/listings/agent/properties/<listing_id>/start-checklist/` | Field Agent | Initialize physical verification checklist |
| `POST` | `/api/listings/agent/properties/<listing_id>/checklist/save/` | Field Agent | Save checklist answers, photos, and remarks |
| `POST` | `/api/listings/agent/properties/<listing_id>/send-otp/` | Field Agent | Send verification OTP to property owner |
| `POST` | `/api/listings/agent/properties/<listing_id>/verify-otp/` | Field Agent | Verify OTP and grant `Verified Badge` |
| `PATCH` | `/api/listings/admin/properties/<listing_id>/status/` | Admin Only | Update moderation status (`approved`, `rejected`, `flagged`) |
| `POST` | `/api/listings/admin/properties/<listing_id>/send-payment-link/` | Admin Only | Generate flat Razorpay payment link for user's selected plan (0% GST) |
| `GET` | `/api/listings/admin/properties/pending/` | Admin Only | List pending/flagged properties requiring moderation (with `admin_action_type` & quota) |
| `GET/PUT` | `/api/listings/admin/verification-fee/` | Admin Only | View or update default physical verification fee config |
| `GET` | `/api/listings/verification-fee/` | Public / Creator | Step 5 dynamic fee from `VERIFIED_TAG` plan (flat price, 0% GST; supports `?role=OWNER`) |
| `GET` | `/api/listings/admin/properties/<id>/generate-verification-payment/` | Admin Only | Pre-fill modal data for verification payment (role-specific flat price) |
| `GET` | `/api/listings/properties/<id>/verification-payment-page/` | Owner / Creator | Page 1: Verification fee payment checkout with locked listing plan preview |
| `POST` | `/api/listings/properties/<id>/initiate-verification-payment/` | Owner / Creator | Initiate Razorpay order for physical verified tag fee (auto-fulfills if ₹0 promotional fee) |
| `POST` | `/api/listings/properties/<id>/verify-verification-payment/` | Authenticated | Confirm verification fee paid (`verification_fee_paid=True`); returns `book_slot_url` |
| `POST` | `/api/listings/properties/<id>/book-inspection-slot/` | Authenticated | Book inspection slot (requires fee paid; auto-assigns agent with Fix 2 fallback) |
| `POST` | `/api/listings/properties/<id>/reschedule-inspection-slot/` | Authenticated | Reschedule inspection slot (enforces 2-hour policy on upcoming appointments; permits past missed slot recovery) |
| `POST` | `/api/listings/properties/<id>/request-verified-tag/` | Owner / Creator | Self-service: Request verified badge on existing approved/live listing (alias: `/request-verification/`) |
| `POST` | `/api/listings/properties/<id>/cancel-verification-request/` | Owner / Creator | Opt out / cancel verified tag request, cancel pending inspection slots, and proceed to choose a standard plan |
| `POST` | `/api/agent/properties/<id>/reject-verification/` | Field Agent / Admin | Officially reject/fail physical verification with reason; resets tag and alerts owner & admin |
| `GET/POST` | `/api/advertise/` | Authenticated / Admin | Post or list advertisements (model: `AdvertisementRequest`; aliases: `/api/advertise/my/`, `/api/listings/admin/property-requests/`) |
| `GET` | `/api/advertise/plans/` | Public / Authenticated | View active advertising packages (`POST_PLAN`) |
| `GET` | `/api/advertise/calendar-availability/` | Public / Authenticated | Check daily slot availability, capacity, holds & continuous date availability |
| `POST` | `/api/advertise/checkout-hold/` | Authenticated | Acquire 15-minute temporary reservation lock before payment |
| `DELETE` | `/api/advertise/checkout-hold/` | Authenticated | Explicitly release 15-minute temporary checkout hold |
| `GET` | `/api/advertise/<id>/payment-page/` | Submitter / Admin | View post-approval payment page with 48-hour approval countdown timer (alias: `/pay/`) |
| `POST` | `/api/advertise/<id>/select-plan/` | Submitter | Select plan, lock calendar slot dates, create Razorpay order & acquire hold |
| `POST` | `/api/advertise/<id>/verify-payment/` | Submitter / Admin | Verify Razorpay payment signature, auto-schedule campaign, and notify user |
| `POST` | `/api/advertise/<id>/resubmit/` | Submitter | Resubmit ad after admin revision request (auto-clears lapsed dates) |
| `POST` | `/api/advertise/<id>/cancel/` | Submitter | Cancel ad request before live run, release booked slots/holds & trigger refund |
| `POST` | `/api/admin/advertise/<id>/send-message/` | Admin Only | Send chat message on ad request |
| `POST` | `/api/admin/advertise/<id>/send-payment-request/` | Admin Only | Issue Razorpay payment link for ad posting |
| `PATCH` | `/api/admin/advertise/<id>/status/` | Admin Only | Update request status (`approved`, `rejected`, `needs_revision`) |
| `PATCH` | `/api/admin/advertise/<id>/` | Admin Only | Update request fields; automatically syncs linked `BannerCampaign` dates/targeting |
| `GET/POST` | `/api/admin/advertise/<id>/create-banner/` | Admin Only | Pre-fill banner data / Publish ad directly into Add Banner section (`BannerCampaign`) |
| `GET` | `/api/listings/boost-plans/` | Public / Authenticated | List available top-slot boost plans (role-filtered; 7, 15, 30 days) |
| `POST` | `/api/listings/properties/<listing_id>/boost/` | Owner / Agent / Builder | Initiate Razorpay order for showing property on top |
| `POST` | `/api/listings/properties/<listing_id>/boost/verify/` | Owner / Agent / Builder | Verify payment and activate top-slot featured status |
| `GET` | `/api/listings/properties/<listing_id>/edit-request/` | Owner / Admin | Check edit request eligibility (`can_submit_edit_request`), active draft, and diff |
| `POST` | `/api/listings/properties/<listing_id>/edit-request/` | Owner / Admin | Submit proposed modifications for live approved listing (Approach B: zero downtime, 1-lifetime limit) |
| `POST` | `/api/listings/properties/<listing_id>/edit-request/cancel/` | Owner / Admin | Withdraw in-flight edit request before review; restores owner's single edit request quota |
| `GET` | `/api/advertise/<request_id>/edit-request/` | Submitter / Admin | Check advertisement edit eligibility, active request, and diff (aliases: `/api/builder-agent/advertise/...`, `/api/builder/advertise/...`, `/api/listings/property-requests/...`) |
| `POST` | `/api/advertise/<request_id>/edit-request/` | Submitter / Admin | Submit proposed modifications for live approved advertisement (Approach B: zero downtime, 1-lifetime limit) |
| `POST` | `/api/advertise/<request_id>/edit-request/cancel/` | Submitter / Admin | Withdraw in-flight advertisement edit request before review; restores edit quota |
| `GET` | `/api/listings/admin/edit-requests/` | Admin Only | List all submitted change requests with filtering by `status` and `target_type` |
| `GET` | `/api/listings/admin/edit-requests/<change_id>/` | Admin Only | Retrieve detailed edit request with before/after comparison diff and audit metadata |
| `POST` | `/api/listings/admin/edit-requests/<change_id>/action/` | Admin Only | Review action: `APPROVE` (merge whitelisted changes), `REJECT`, `REQUEST_REVISION`, or `RESET_QUOTA` |

---

## 1. Unified Property Creation & Subscription Lifecycle

The property posting system unifies all user roles (**Owner, Agent, Builder, Buyer**) into a single, cohesive module governed by admin-configured subscription packages.

### End-to-End Workflow:
```text
[User opens Ad Post]
        │
        ▼
GET /api/listings/properties/eligibility/
        │
        ├───────────────────────────────────────────────────────┐
        │ requires_plan_selection = true                        │ requires_plan_selection = false
        │ (New user OR subscription quota full)                  │ (Active subscription with quota remaining)
        ▼                                                       ▼
[Step 1: Select Plan from Admin Catalog]              [Frontend automatically hides plan selection]
        │                                                       │
        ▼                                                       ▼
[Step 2: Fill Property Requirements & Media]           [Fill Property Requirements & Media]
        │                                                       │
        ▼ POST /api/listings/properties/                        ▼ POST /api/listings/properties/
(with selectedPlanId)                                  (under active subscription quota)
Status: pending | requires_payment: true               Status: pending | requires_payment: false
        │                                                       │
        ▼                                                       ▼
[Admin Moderation Queue]                               [Admin Moderation Queue]
Shows: APPROVE_AND_SEND_PAYMENT                        Shows: APPROVE_DIRECTLY (e.g., 2/5 used)
        │                                                       │
        ▼ POST admin/.../send-payment-link/                    ▼ PATCH admin/.../status/ {"moderation_status": "approved"}
[Flat Razorpay Link Generated (0% GST)]                 [Directly Published Live (is_active=true)]
        │
        ▼ User completes payment
[Webhook activates UserSubscription (5 ads)]
[Ad #1 auto-approved & published live!]
```

---

### Step 0: Check Posting Eligibility & Subscription Status
#### `GET /api/listings/properties/eligibility/`
*(Alias: `/api/listings/properties/check-subscription/`)*

**Headers:** `Authorization: Bearer <access_token>`

#### Response `200 OK` (New User / Quota Full):
```json
{
  "can_post": true,
  "requires_plan_selection": true,
  "has_active_subscription": false,
  "active_listings_count": 0,
  "max_allowed": 0,
  "remaining_listings": 0,
  "current_plan": null,
  "available_plans": [
    {
      "id": 1,
      "name": "Standard 5-Ad Pack",
      "price": "499.00",
      "duration_days": 30,
      "max_listings": 5,
      "features": ["Post up to 5 properties", "30-day validity", "Admin verified tag"]
    }
  ],
  "message": "Please select a plan to submit your property ad for admin verification."
}
```

#### Response `200 OK` (Active Subscription with Remaining Quota):
```json
{
  "can_post": true,
  "requires_plan_selection": false,
  "has_active_subscription": true,
  "active_listings_count": 1,
  "max_allowed": 5,
  "remaining_listings": 4,
  "current_plan": {
    "id": 1,
    "name": "Standard 5-Ad Pack",
    "price": "499.00",
    "duration_days": 30,
    "max_listings": 5,
    "expires_at": "2026-10-23T12:00:00Z"
  },
  "available_plans": [],
  "message": "You have 4 listing(s) remaining in your Standard 5-Ad Pack."
}
```

> [!TIP]
> **Frontend Implementation Rule**: When `requires_plan_selection === false`, the frontend MUST automatically hide the subscription plan selection screen and take the user directly to the property specification form.

---

### Step 1: Submit Property Listing
### `POST /api/listings/properties/`
Creates a new property listing. Both modern **camelCase** and standard **snake_case** payloads are fully supported with 100% data fidelity:
* **Key Normalization**:
  * `built_up_area` / `builtUpArea` $\rightarrow$ saved to `builtup_area`.
  * `age_of_property` / `ageOfProperty` $\rightarrow$ saved to `property_age`.
  * `selected_plan_id` / `selectedPlanId` / `verified_tag_plan_id` $\rightarrow$ saved to `selected_plan`.
  * `request_verified_tag` / `requestVerifiedTag` $\rightarrow$ triggers verification workflow and notification signals.
* **Pure snake_case `specs_payload`**: All category-specific specifications (`pg_room_type`, `pg_food_included`, `pg_type`, `boundary_wall`, `shed_height`, `approach_road_width`, `owner_plot_type`, `owner_plot_area`) are stored **strictly in snake_case** without duplicate camelCase keys.

* **When `requires_plan_selection: true`**: Pass `selected_plan_id` (or `selectedPlanId`). The ad is saved with `requires_payment=True`, `payment_status="pending"`, `moderation_status="pending"`, and `is_active=False`. No HTTP 402 error is returned.
* **When `requires_plan_selection: false`**: `selected_plan_id` is not required. The ad is automatically covered under the user's active subscription (`requires_payment=False`, `payment_status="not_required"`).

> [!NOTE]
> **Builder Agent Access**: Builder Agents (Independent Brokers) can also post properties directly via `POST /api/builder-agent/properties/` with identical payload specifications.

#### Headers
```http
Authorization: Bearer <access_token>
Content-Type: application/json (or multipart/form-data when uploading files)
```

#### Complete 62-Field JSON Payload Example

```json
{
  "selectedUser": "agent",
  "listingMode": "property",
  "currentStep": 5,

  "listingTitle": "Luxury 3BHK Sun-facing Villa near Silicon Valley",
  "listingType": "Rent",
  "propertyCategory": "Residential",
  "propertyType": "Villa",
  "projectSellType": "Resale",

  "city": "Bhubaneswar",
  "locality": "Patia",
  "subLocality": "Infocity Road",
  "apartmentName": "Green Valley Villas",
  "houseNumber": "Villa #42",
  "landmark": "Near KIIT University Gate 3",
  "pincode": "751024",
  "latitude": 20.3541,
  "longitude": 85.8152,

  "bedrooms": "3 BHK",
  "bathrooms": 3,
  "balconies": 2,
  "carpetArea": "2400 sqft",
  "builtupArea": "2850 sqft",
  "superBuiltupArea": "3100 sqft",
  "totalFloors": "2",
  "floorNumber": "Ground",
  "furnishingStatus": "Furnished",
  "facingDirection": "East",
  "parkingType": "Covered",
  "possessionStatus": "Ready to Move",
  "propertyAge": "0-1 years",

  "price": "45000",
  "priceUnit": "/mo",
  "priceNegotiable": true,
  "maintenanceCharges": "3000/mo",
  "securityDeposit": "90000",

  "amenities": ["Lift", "Gym", "Swimming Pool", "24/7 Security", "Power Backup", "Clubhouse"],
  "customAmenities": ["Private Garden", "Solar Water Heating"],

  "videoUrl": "https://youtube.com/watch?v=demo123",
  "shareMobileNumber": true,
  "requestVerifiedTag": true,
  "photos": [
    "https://storage.citynest.in/properties/villa1.jpg",
    "https://storage.citynest.in/properties/villa2.jpg"
  ],
  "documents": [
    "https://storage.citynest.in/docs/rent_agreement.pdf"
  ]
}
```

#### Category-Specific Field Specifications

##### A. Residential (Flat / Apartment, House, Villa, Penthouse)
| Field | Type | Description |
|---|---|---|
| `bedrooms` / `noof_bhk` | String | `1 RK`, `1 BHK`, `2 BHK`, `3 BHK`, `4 BHK`, `5+ BHK` |
| `bathrooms` | Integer | Total washrooms/bathrooms (1, 2, 3, etc.) |
| `balconies` | Integer | Number of balconies |
| `carpetArea` | String | Carpet area (e.g. `1450 sqft`) |
| `builtupArea` | String | Built-up area (e.g. `1750 sqft`) |
| `superBuiltupArea` | String | Super built-up area (e.g. `2050 sqft`) |
| `totalFloors` | String | Total floors in building |
| `floorNumber` | String | Floor of unit (e.g. `4`, `Ground`) |
| `furnishingStatus` | String | `Furnished`, `Semi-Furnished`, `Unfurnished` |
| `parkingType` | String | `Covered`, `Open`, `None` |
| `possessionStatus` | String | `Ready to Move`, `Under Construction` |
| `propertyAge` | String | `Under Construction`, `0-1 years`, `1-5 years`, `5-10 years`, `10+ years` |

##### B. Plot / Land
| Field | Type | Description |
|---|---|---|
| `plotArea` | String | Area with unit (e.g. `2400 sqft`, `2 Guntha`) |
| `plotLength` | String | Length in feet/meters |
| `plotBreadth` | String | Breadth/width in feet/meters |
| `boundaryWall` | Boolean | `true` if perimeter boundary wall exists |
| `floorsAllowed` | Integer | Max permissible construction floors (e.g. `4`) |
| `openSides` | Integer | Number of road-facing open sides (1, 2, 3, 4) |

##### C. Commercial Office & Warehouse / Godown
| Field | Type | Description |
|---|---|---|
| `ceilingHeight` | String | Clear ceiling height (e.g. `22 ft`) |
| `entranceWidth` | String | Container / truck entry width (e.g. `30 ft`) |
| `powerLoad` | String | Sanctioned 3-phase power load (e.g. `50 kVA`) |
| `washrooms` | Integer | Dedicated washrooms |
| `liftAvailable` | Boolean | Goods or passenger lift availability |
| `securityCabin` | Boolean | Guard house / entry cabin availability |

##### D. PG / Co-living
| Field | Type | Description |
|---|---|---|
| `pgRoomType` | String | `Single`, `Double Sharing`, `Triple Sharing`, `Four Sharing` |
| `foodIncluded` | Boolean | Whether meals are included in rent |
| `noticePeriod` | String | Required notice period (e.g. `1 Month`, `15 Days`) |
| `rulesGateClosingTime` | String | Gate curfew (e.g. `10:30 PM`) |

---

## 2. Multi-Step Draft Persistence

The draft endpoint persists user progress across Steps 1 to 5 (or 7) so users never lose their entered form data across page reloads.

### `GET /api/listings/draft/`
Retrieves the saved draft for the logged-in user.

### `POST /api/listings/draft/`
Saves or updates draft progress.

**Payload:**
```json
{
  "step": 3,
  "draft_data": {
    "selectedUser": "owner",
    "listingTitle": "Spacious 2BHK in Patia",
    "listingType": "Rent",
    "propertyCategory": "Residential",
    "propertyType": "Flat",
    "city": "Bhubaneswar",
    "locality": "Patia",
    "pincode": "751024",
    "bedrooms": "2 BHK",
    "bathrooms": 2,
    "carpetArea": "1100 sqft"
  }
}
```

### `DELETE /api/listings/draft/`
Clears saved draft upon successful listing creation or explicit user cancellation.

---

## 3. Public Multi-Facet Search

### `GET /api/listings/public/`
**Permissions:** Public (No authentication required)

#### Query Parameters:
* `city` (string, case-insensitive, e.g. `Bhubaneswar`)
* `locality` (string, partial match, e.g. `Patia`)
* `property_type` (string, e.g. `Flat`, `House`, `Villa`, `Plot`, `Commercial Office`, `Warehouse`, `PG`)
* `listing_type` (string: `Rent` / `Buy` / `Sale`)
* `sale_type` (string: `Resale` / `New` / `Commercial`)
* `noof_bhk` (string: `1 BHK`, `2 BHK`, `3 BHK`, `4 BHK`)
* `furnishing` (string: `Furnished`, `Semi-Furnished`, `Unfurnished`)
* `facing_direction` (string: `East`, `North`, `West`, `South`)
* `possession_status` (string: `Ready to Move`, `Under Construction`)
* `price_min` / `price_max` (numeric)
* `verified_only` (boolean: `true` to filter verified badge properties)
* `search` / `q` (keyword match across title, address, locality, city)
* `ordering` / `sort`: `price_asc`, `price_desc`, `newest`

---

## 4. Verified Tag Property Lifecycle & Two-Stage Payment Workflow

Owners can request the **Verified Tag / Badge** (`request_verified_tag=True`) during property submission or later via self-service. When requested, the listing undergoes a specialized two-stage payment and verification lifecycle:
1. **Stage 1 (Page 1):** Physical Verification Fee Payment & Slot Booking.
2. **On-Site Physical Inspection:** CityNest Field Agent visit, checklist completion, and owner OTP verification.
3. **Stage 2 (Page 2):** Listing Plan Payment (at locked/overridden price) to publish the verified listing live.

```mermaid
flowchart TD
    A["1. Owner Submits Listing<br/>(selected_plan_id + request_verified_tag=True)"] --> B["2. Admin Reviews Listing<br/>(APPROVE with optional PLAN_OVERRIDE)"]
    B --> C["is_active = False<br/>action_section: VERIFICATION_PAYMENT_PENDING"]
    C --> D["Page 1: Verification Payment Page<br/>(GET /verification-payment-page/)<br/>Previews Locked Listing Plan (Crossed-Out Original + Override)"]
    D --> E["Owner Pays Verification Fee<br/>(0% GST, ₹0 promotional auto-fulfillment)"]
    E --> F["Owner Books Slot<br/>(POST /book-inspection-slot/)<br/>action_section: INSPECTION_SCHEDULED"]
    F --> G["CityNest Field Agent Inspection Visit"]
    G --> H{"Field Agent Inspection Result"}
    
    H -- "Agent Verifies OTP" --> I["verification_status = 'verified'<br/>Slot marked COMPLETED<br/>approved_at Clock Reset (14 days)"]
    H -- "Missed Visit / Owner Absent" --> J1["POST /api/agent/properties/{id}/missed-visit/<br/>Retains Badge & Fee; Owner Reschedules Slot"]
    H -- "Agent Rejects / Owner Cancels" --> J2["verification_status = 'unverified'<br/>request_verified_tag = False<br/>approved_at Clock Reset (14 days)"]
    
    J1 --> F
    I --> K{"Active Quota Expired During Inspection?"}
    J2 --> L{"Is Paid Plan or Free/Quota?"}
    
    K -- "Quota Still Valid / Free Plan (₹0)" --> M["Auto-Activated Immediately!<br/>(is_active = True, expires_at set)"]
    K -- "Quota Expired While Awaiting Visit" --> N["Switches to Page 2 Payment Page<br/>requires_payment = True, is_active = False"]
    
    L -- "Paid Plan (Price > ₹0)" --> O["Page 2: Listing Payment Page<br/>(GET /payment-page/)<br/>Displays Locked Plan / Admin Override Price"]
    L -- "Free Plan (₹0) / Active Quota" --> M
    N --> O
    
    O --> P["Owner Pays Listing Plan<br/>(POST /activate-plan/ + /verify-plan-payment/)"]
    P --> Q["Listing Goes LIVE (is_active = True)<br/>With VERIFIED Badge (if OTP verified) or Standard (if cancelled/rejected)"]
```

### Key Endpoints:

#### 1. Page 1: Verification Payment Checkout Page
`GET /api/listings/properties/<listing_id>/verification-payment-page/`
* **Access:** Owner / Creator / Admin
* **Purpose:** Displays the verified badge checkout page. Renders the dynamic verification fee (0% GST) and previews the locked listing plan (showing crossed-out original price and admin override discount if applicable).
* **Response `200 OK`:**
```json
{
  "listing_id": "LST2610120001",
  "listing_title": "Grand Luxury Villa",
  "verification_fee": "999.00",
  "verification_fee_paid": false,
  "is_free_promo": false,
  "action_section": "VERIFICATION_PAYMENT_PENDING",
  "locked_plan": {
    "plan_id": 4,
    "plan_name": "Premium Owner Plan",
    "original_price": "2999.00",
    "effective_price": "1999.00",
    "is_plan_overridden": true,
    "override_price": "1999.00",
    "override_reason": "Special inaugural discount"
  }
}
```

#### 2. Initiate Verification Fee Payment
`POST /api/listings/properties/<listing_id>/initiate-verification-payment/`
* **Access:** Owner / Creator
* **Behavior:** Resolves dynamic verification fee (flat fee, 0% GST).
  * If fee is `> ₹0`: Generates Razorpay order with `PaymentPurpose.LISTING_VERIFICATION`.
  * If fee is `₹0.00` (promotional/waived): Automatically sets `verification_fee_paid = True`, `verification_status = "pending"`, and returns `status: "payment_not_required"` with `book_slot_url`.
* **Response `200 OK` (Standard Paid):**
```json
{
  "status": "payment_required",
  "listing_id": "LST2610120001",
  "listing_title": "Grand Luxury Villa",
  "fee_amount": 999.0,
  "razorpay_order_id": "order_verif_9f3a1b",
  "amount": 99900,
  "currency": "INR",
  "key_id": "rzp_test_..."
}
```

#### 3. Confirm Verification Payment
`POST /api/listings/properties/<listing_id>/verify-verification-payment/`
* **Access:** Owner / Creator / Admin
* **Payload:** `{"order_id": "order_verif_9f3a1b", "payment_id": "pay_test_..."}`
* **Result:** Marks `verification_fee_paid = True`, `verification_status = "pending"`, dispatches in-app notification to owner, and returns `book_slot_url: "/owner/properties/<id>/book-inspection-slot"`.

#### 4. Book Inspection Slot
`POST /api/listings/properties/<listing_id>/book-inspection-slot/`
* **Access:** Owner / Creator
* **Payload:**
```json
{
  "scheduled_datetime": "2026-10-20T10:00:00+05:30",
  "slot_start": "2026-10-20T10:00:00+05:30",
  "slot_end": "2026-10-20T11:00:00+05:30",
  "remarks": "Morning visit preferred."
}
```
* **Result:** Validates operating business hours and holidays. Runs intelligent agent auto-assignment with tie-breaker (territory match, lowest workload, random fallback). If no agent is available, gracefully marks slot pending and alerts admin manual assignment queue. Returns assigned agent's name and contact number.

#### 5. Reschedule Inspection Slot
`POST /api/listings/properties/<listing_id>/reschedule-inspection-slot/`
* **Access:** Owner / Creator
* **Policy:** Cannot reschedule within 2 hours of upcoming appointment (returns `400 Bad Request`). Allows flexible rescheduling for past missed visits. Re-evaluates agent availability.

#### 6. Self-Service Verified Tag Request (Existing Listings)
`POST /api/listings/properties/<listing_id>/request-verified-tag/`  
*(Alias: `POST /api/listings/properties/<listing_id>/request-verification/`)*
* **Access:** Owner / Creator of an existing approved or live listing.
* **Result:** Sets `request_verified_tag = True` and transitions property into the verification payment and slot booking pipeline.

#### 7. Opt-Out / Cancel Verified Tag Request
`POST /api/listings/properties/<listing_id>/cancel-verification-request/`
* **Access:** Owner / Creator
* **Behavior:** Cancels active inspection slots and notifies assigned agent. Resets `request_verified_tag = False` and `verification_status = "unverified"`. Refreshes 14-day approval window and directs owner to Page 2 (`/payment-page`) to publish as a standard unverified listing without refund.

#### 8. Field Agent Verification & Two-Factor OTP
* `POST /api/agent/properties/<id>/start-checklist/` — Agent begins inspection. Verifies `moderation_status == "approved"`, marks `InspectionSlot.status = "in_progress"`, and sends "Inspector On-Site" alert to owner.
* `POST /api/agent/properties/<id>/checklist/save/` — Agent uploads site photos and completes checklist.
* `POST /api/agent/properties/<id>/send-otp/` — Sends 6-digit OTP to owner: valid for 15 minutes.
* `POST /api/agent/properties/<id>/verify-otp/` — Agent enters OTP. Marks active `InspectionSlot.status = "completed"`, grants `verification_status = "verified"`, and refreshes 14-day approval validity clock.
  * If owner is on a Free Plan or active quota: Listing is auto-activated immediately!
  * If paid plan required: Routes owner to Page 2 (`/payment-page`) for listing plan payment.
* `POST /api/agent/properties/<id>/missed-visit/` — Agent records owner absent or premises locked. Slot cancelled for rescheduling; verified badge request and paid fee preserved.
* `POST /api/agent/properties/<id>/reject-verification/` — Agent formally rejects verification with reason. Badges cleared; owner routed to standard plan publishing.

#### 9. Page 2: Listing Plan Payment & Live Publishing
* `GET /api/listings/properties/<id>/payment-page/` — Displays locked plan / admin override price.
* `POST /api/listings/properties/<id>/activate-plan/` — Initiates listing payment order (or activates if free/quota).
* `POST /api/listings/properties/<id>/verify-plan-payment/` — Verifies payment and publishes listing live on search with the `VERIFIED` badge.

---

## 5. Admin Property Moderation Queue & Payment Link Workflow

Admin reviews all pending listings submitted by any user role (**Owner, Agent, Builder, Buyer**). The interface distinguishes between ads covered by an active subscription and ads requiring initial plan payment.

### 1. View Pending Properties Moderation Queue
#### `GET /api/listings/admin/properties/pending/`
**Headers:** `Authorization: Bearer <admin_token>`

**Response `200 OK`:**
```json
[
  {
    "id": 84,
    "listing_id": "LST2309260012",
    "listingTitle": "Luxury 3BHK Apartment in Patia",
    "owner": {
      "id": 15,
      "name": "Dibyalochan",
      "email": "user@example.com",
      "mobile_number": "9876543210"
    },
    "moderation_status": "pending",
    "payment_status": "pending",
    "requires_payment": true,
    "selected_plan": 1,
    "selected_plan_name": "Standard 5-Ad Pack",
    "selected_plan_price": "499.00",
    "admin_action_type": "APPROVE_AND_SEND_PAYMENT",
    "user_subscription_info": {
      "has_active_subscription": false,
      "plan_name": null,
      "quota_used": 0,
      "remaining_quota": 0,
      "max_quota": 0,
      "is_covered": false
    },
    "created_at": "2026-09-23T12:00:00Z"
  },
  {
    "id": 85,
    "listing_id": "LST2309260013",
    "listingTitle": "Cozy 2BHK Flat near Infocity",
    "owner": {
      "id": 15,
      "name": "Dibyalochan",
      "email": "user@example.com",
      "mobile_number": "9876543210"
    },
    "moderation_status": "pending",
    "payment_status": "not_required",
    "requires_payment": false,
    "selected_plan": null,
    "admin_action_type": "APPROVE_DIRECTLY",
    "user_subscription_info": {
      "has_active_subscription": true,
      "plan_name": "Standard 5-Ad Pack",
      "quota_used": 1,
      "remaining_quota": 4,
      "max_quota": 5,
      "is_covered": true
    },
    "created_at": "2026-09-23T12:30:00Z"
  }
]
```

#### Admin Action Logic:
| `admin_action_type` | Scenario | Admin UI Action |
|---|---|---|
| `APPROVE_AND_SEND_PAYMENT` | User selected a plan; payment is pending | Admin clicks **"Approve & Generate Payment Link"** $\rightarrow$ Calls `POST /api/listings/admin/properties/<id>/send-payment-link/` |
| `APPROVE_DIRECTLY` | User has active subscription with remaining quota | Admin clicks **"Approve"** directly $\rightarrow$ Calls `PATCH /api/listings/admin/properties/<id>/status/` with `{"moderation_status": "approved"}` |

---

### 2. Admin Generates Flat Payment Link for Plan
#### `POST /api/listings/admin/properties/<listing_id>/send-payment-link/`
*(Alias: `/api/listings/properties/<listing_id>/send-payment-link/`)*

**Headers:** `Authorization: Bearer <admin_token>`

**Request Body (Optional overrides):**
```json
{
  "amount": 499.00,
  "note": "Approved listing package - 5 Ads Pack"
}
```
*(If `amount` is omitted, defaults to the exact price of the user's selected plan).*

> [!IMPORTANT]
> **Zero GST Policy**: The payment link is generated for the exact flat price of the plan (e.g. ₹499.00 flat) with **0% GST markup** as requested.

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Payment link generated and sent to owner successfully.",
  "listing_id": "LST2309260012",
  "payment_link": "https://rzp.io/i/plink_99887766",
  "payment_link_id": "plink_99887766",
  "amount": 499.0,
  "base_amount": 499.0,
  "gst_rate": "0%",
  "gst_amount": 0.0,
  "total_amount": 499.0,
  "plan_id": 1,
  "plan_name": "Standard 5-Ad Pack"
}
```
*Dispatches an in-app notification to the listing owner with the direct payment URL.*

---

### 3. Payment Fulfillment & Auto-Publishing
When the user pays via the Razorpay link:
1. Razorpay webhook signals `fulfill_service(SUBSCRIPTION)`.
2. The user's `UserSubscription` record is activated (e.g., granting a 5-ad quota for 30 days).
3. The linked `PropertyListing` is automatically updated:
   - `payment_status = "paid"`
   - `requires_payment = False`
   - `moderation_status = "approved"`
   - `is_active = True`
   - `expires_at = now + 30 days`
4. The property immediately appears on the public marketplace directory!
5. For subsequent ads (Ads 2 to 5):
   - `GET /api/listings/properties/eligibility/` returns `requires_plan_selection: false`.
   - Frontend skips the plan selection screen.
   - Admin freely approves submitted ads without generating payment links.

---

## 6. Admin Moderation & Partner Post Request Workflow

### 1. User Submits Post Request / Partner With Us (`POST /api/listings/admin/property-requests/`)
Users (including **`BUYER`**, `OWNER`, `AGENT`, `BUILDER`) submit property requests selecting their preferred **Post Plan**:
```json
{
  "title": "2 BHK Luxury Apartment in Patia",
  "postType": "New Project",
  "description": "Looking to sell 2 BHK apartment with modular kitchen.",
  "name": "Rohan Mehra",
  "email": "rohan@example.com",
  "phone": "9876543210",
  "planId": 158,
  "agreeToTerms": true
}
```
*Stores `plan`, `plan_name`, and `plan_price` automatically on the `PropertyRequest`.*

---

### 2. Admin "Generate Bill" (`GET /api/listings/admin/property-requests/<request_id>/send-payment-request/`)
Fetches the pre-calculated bill automatically filled with the user's selected plan (flat price, 0% GST):
```json
{
  "request_id": "PR-2026-0018",
  "title": "2 BHK Luxury Apartment in Patia",
  "plan_id": 158,
  "plan_name": "Buyer Single Property Post",
  "plan_price": 299.0,
  "base_amount": 299.0,
  "gst_rate": "0%",
  "gst_amount": 0.0,
  "total_amount": 299.0,
  "submitter_name": "Rohan Mehra",
  "submitter_email": "rohan@example.com",
  "submitter_phone": "9876543210",
  "status": "pending",
  "payment_status": "pending"
}
```

---

### 3. Admin Generates Payment Link (`POST /api/listings/admin/property-requests/<request_id>/send-payment-request/`)
Issues an official Razorpay payment link sent to the user via In-App Notification and SMS/Email:
```json
{
  "note": "Approved post listing package",
  "amount": 299.00
}
```
*(If `amount` is omitted, automatically defaults to the selected plan's price).*

**Response:**
```json
{
  "success": true,
  "message": "Payment request of ₹299.00 sent successfully.",
  "transaction_id": "TXN2109260059",
  "payment_link": "https://rzp.io/rzp/83HIlDK",
  "paymentLink": "https://rzp.io/rzp/83HIlDK",
  "bill": {
    "plan_name": "Buyer Single Property Post",
    "base_amount": 299.0,
    "gst_amount": 0.0,
    "total_amount": 299.0
  }
}
```

---

### 4. Payment Confirmation & Admin Add Banner Placement (`POST /api/listings/admin/property-requests/<request_id>/status/`)
When the user pays via the link (or webhook / admin update):
```json
{
  "status": "approved",
  "payment_status": "paid",
  "note": "Payment verified"
}
```
**Result & Workflow:** 
- **Decoupled from PropertyListing**: Ad post requests do **NOT** auto-publish into marketplace listings (`PropertyListing`).
- Instead, the ad request is marked `ready_for_banner: true` (`payment_status: "paid"`).
- Admin receives an in-app notification: *"Payment of ₹... received for Ad Request #... Ready to be posted in Add Banner section."*
- Admin manually reviews the ad and posts it into the **Add Banner** section (`BannerCampaign`) using `POST /api/listings/admin/property-requests/<request_id>/create-banner/`.
- If the user was already covered by an active subscription plan, Admin can post to the Add Banner section directly without requiring a payment link.

---

### 5. Buyer Role Listing Permissions & Eligibility
* `GET /api/listings/properties/eligibility/`: Allowed for `BUYER` (returns active quota or available Post Plans).
* `POST /api/listings/properties/`: Allowed for `BUYER` when an active post quota is present.

---

---

## 7. Show Property on Top / Boost Property (Featured Promotion)

Allows property creators (**`OWNER`**, **`AGENT`**, **`BUILDER`**, **`BUILDER_AGENT`**) to boost their property so it ranks at the **very top of search results** with a **"⭐ Featured"** badge.

> [!NOTE]
> **Role Restriction**: `BUYER` role is strictly blocked (`403 Forbidden`). Only listing owners or Administrators can promote properties.

### 1. Available Boost Plans
#### `GET /api/listings/boost-plans/` (alias: `/api/listings/properties/boost-plans/`)
Returns available boost/promote plans for showing property on top. Automatically prioritizes user-specific personalized discount plans at the top (if assigned by Admin) and omits private plans of other users.

**Response:**
```json
[
  {
    "id": 1,
    "name": "7 Days on Top",
    "durationDays": 7,
    "price": 499.00,
    "badgeText": "Featured",
    "features": ["Pinned to Top of Search", "⭐ Featured Badge", "3x More Inquiries", "Active for 7 Days"],
    "isPopular": false
  },
  {
    "id": 2,
    "name": "15 Days on Top",
    "durationDays": 15,
    "price": 899.00,
    "badgeText": "Featured",
    "features": ["Pinned to Top of Search", "⭐ Featured Badge", "5x More Inquiries", "Active for 15 Days"],
    "isPopular": true
  },
  {
    "id": 3,
    "name": "30 Days on Top",
    "durationDays": 30,
    "price": 1499.00,
    "badgeText": "Premium Featured",
    "features": ["Pinned to Top of Search", "⭐ Premium Featured Badge", "Active for 30 Days"],
    "isPopular": false
  }
]
```

---

### 2. Initiate Boost Payment
#### `POST /api/listings/properties/<listing_id>/boost/`
**Headers:** `Authorization: Bearer <token>`
**Body:**
```json
{
  "durationDays": 15,
  "amount": 899.00
}
```
**Response:**
```json
{
  "success": true,
  "message": "Boost order created for listing '2 BHK Apartment in Patia'.",
  "listingId": "LST2109260084",
  "listingTitle": "2 BHK Apartment in Patia",
  "durationDays": 15,
  "base_amount": 899.00,
  "gst_amount": 0.00,
  "total_amount": 899.00,
  "amount_paise": 89900,
  "currency": "INR",
  "razorpay_order_id": "order_Tk6NfR9MuxxJTY",
  "order_id": "order_Tk6NfR9MuxxJTY",
  "key_id": "rzp_test_...",
  "receipt": "boost_LST2109260084_1789990814"
}
```

---

### 3. Verify Payment & Activate Top Placement
#### `POST /api/listings/properties/<listing_id>/boost/verify/`
**Headers:** `Authorization: Bearer <token>`
**Body:**
```json
{
  "razorpay_order_id": "order_Tk6NfR9MuxxJTY",
  "razorpay_payment_id": "pay_OXYZ123456",
  "razorpay_signature": "...",
  "duration_days": 15,
  "amount": 899.00
}
```
**Response:**
```json
{
  "success": true,
  "message": "Listing '2 BHK Apartment in Patia' is now boosted and pinned to top for 15 days.",
  "listingId": "LST2109260084",
  "isFeatured": true,
  "featuredUntil": "2026-10-06T11:40:14.742374+00:00",
  "durationDays": 15,
  "amount_paid": 899.00
}
```

---

### 4. Search Ranking, Featured & Popular Badges
* In `GET /api/listings/properties/public/`, all results are sorted by `-is_featured` first, ensuring boosted properties always float above standard listings.
* An optional `?featured=true` filter allows users to view only featured properties.
* An optional `?popular=true` filter allows users to view only trending / high-engagement properties.
* Sorting: `?sort=popular` (or `?ordering=popular`) ranks properties by `"-is_featured", "-is_popular", "-views_count", "-created_at"`.
* When `featuredUntil` expires, the property is automatically demoted back to its standard position in real time.
* **Admin Management**: Admins can toggle popular status via `POST /api/listings/admin/properties/<listing_id>/toggle-popular/` or through Django Admin.
* **Auto-Evaluation**: Background command `python manage.py evaluate_popular_properties --threshold=50` automatically promotes properties with high view/enquiry velocity.

---

### 5. Public Marketplace Exploration & Poster Role Identification

When buyers browse or inspect properties on the public marketplace, each property clearly identifies who posted it:
1. **Owner** (`OWNER`) — Direct owner listing, 0 brokerage.
2. **Builder Agent** (`BUILDER_AGENT`) — Commercial property agent / broker.
3. **Builder** (`BUILDER`) — Direct developer / construction firm.

*(Note: `CITY_NEST_AGENT` is internal field verification staff assigned to inspect properties for the Verified Tag and never posts listings.)*

#### A. Public Exploration Search
`GET /api/listings/properties/public/?posted_by=owner`
*(Also supports `?postedBy=owner`, `builder_agent`, or `builder`)*

**Query Filters Supported:**
- `listing_type=buy` (or `sale`, `sell`): Properties for purchase/sale.
- `listing_type=rent` (or `lease`): Properties for rent/lease.
- `property_type`: Supports canonical categories and synonyms across buyer tabs:
  - **Under Buy (`listing_type=buy`):**
    - `flat` (matches Flat, Apartment)
    - `villas` (matches Villa, Villas, Bungalow)
    - `new lunch` / `new launch` (matches New Launch, Under Construction, New developments)
    - `office space` (matches Office Space, Commercial Office, IT Park)
    - `shop` (matches Shop, Retail Shop, Showroom)
    - `Residential Plot` (matches Residential Plot, Residential Land, Plots)
    - `Commercial Plot` (matches Commercial Plot, Commercial Land)
    - `Agricultural Land` (matches Agricultural Land, Farmland)
    - `Farm Land` (matches Farm Land, Farmland)
    - `Industrial Plot` (matches Industrial Plot, Industrial Land)
  - **Under Rent / Sell (`listing_type=rent` or `listing_type=sell`):**
    - `Flats` (matches Flat, Apartment)
    - `Houses` (matches House, Independent House)
    - `Builder Floors` (matches Builder Floor, Builder Floore)
    - `Villas` (matches Villa, Villas)
    - `PG` (matches PG, Paying Guest, Co-Living)
    - `Office Space` (matches Office Space, Commercial Office)
    - `Shops` (matches Shop, Retail Shop, Showroom)
    - `Warehousing Spac` (matches Warehouse, Warehousing Space, Godown)
    - `Mandap` (aggregates Mandap venues from PropertyListing and ServiceProvider)
    - `Convention Hall` (aggregates Convention Halls)
    - `Banquet Hall` (aggregates Banquet Halls)
    - `Party Hall` (aggregates Party Halls)
    - `Open Lawn` (aggregates Open Lawns)
- `include_projects=true` (or `type=all`): Unifies developer `BuilderProject` developments into the property response.
- `posted_by=owner` (or `postedBy=owner`): Only listings posted directly by property owners.
- `posted_by=builder_agent` (or `agent`): Only listings posted by licensed commercial builder agents / brokers.
- `posted_by=builder`: Only listings posted directly by real estate builders / developers.
#### B. Public Property Detail
`GET /api/listings/properties/public/<listing_id>/`

**Sample Response Payload:**
```json
{
  "id": 42,
  "listing_id": "LST2809260001",
  "listing_title": "Spacious 3BHK Luxury Apartment",
  "property_price": "8500000.00",
  "posted_by": "BUILDER_AGENT",
  "postedBy": "BUILDER_AGENT",
  "posted_by_label": "Builder Agent",
  "postedByLabel": "Builder Agent",
  "poster_details": {
    "user_id": "BA2809260002",
    "role": "BUILDER_AGENT",
    "role_label": "Builder Agent",
    "name": "Priya Sharma",
    "display_name": "Priya Sharma",
    "agency_name": "Prime Realty Properties",
    "company_name": null,
    "badge": "Builder Agent",
    "is_verified": true,
    "verification_status": "VERIFIED",
    "profile_image": "http://127.0.0.1:8000/media/profile_images/builder_agent/BA2809260002/avatar.jpg",
    "is_owner": false,
    "is_builder_agent": true,
    "is_builder": false,
    "contact_number": "9876543211",
    "contact_number_masked": "98******11"
  },
  "posterDetails": {
    "userId": "BA2809260002",
    "role": "BUILDER_AGENT",
    "roleLabel": "Builder Agent",
    "name": "Priya Sharma",
    "displayName": "Priya Sharma",
    "agencyName": "Prime Realty Properties",
    "companyName": null,
    "badge": "Builder Agent",
    "isVerified": true,
    "verificationStatus": "VERIFIED",
    "profileImage": "http://127.0.0.1:8000/media/profile_images/builder_agent/BA2809260002/avatar.jpg",
    "isOwner": false,
    "isBuilderAgent": true,
    "isBuilder": false,
    "contactNumber": "9876543211",
    "contactNumberMasked": "98******11"
  }
}
```

*Note on Privacy:* If `share_mobile_number` is `false` on the listing, `contact_number` will be `null` and `contact_number_masked` (e.g. `98******11`) will be returned for safe preview.

---

## 8. Verified Tag Physical Inspection Workflow

The Verified Tag provides an on-site physical property inspection by a certified CityNest Field Agent. It uses dynamic role-based pricing from `VERIFIED_TAG` plans in Plan & Commission with flat pricing (0% GST, no extra charges).

### 1. Step 5 Dynamic Verification Fee
#### `GET /api/listings/verification-fee/?role=OWNER`
Returns the dynamic fee configured for the user. Automatically checks for the user's personalized/discounted `VERIFIED_TAG` plan first (if assigned by Admin), then role-based plan, with fallback to default ₹999 if no custom plan exists.
```json
{
  "fee_amount": 399.00,
  "feeAmount": 399.00,
  "base_amount": 399.00,
  "gst_rate": "0%",
  "gst_amount": 0.0,
  "total_amount": 399.00,
  "plan_name": "Owner Verified Tag Pack",
  "plan_id": 184
}
```

---

### 2. Admin Modal Pre-Fill
#### `GET /api/listings/admin/properties/<listing_id>/generate-verification-payment/`
**Headers:** `Authorization: Bearer <admin_token>`
Pre-fills the Admin "Generate Payment" modal with listing details, owner contact, and flat pricing breakdown:
```json
{
  "listing_id": "LST2109260084",
  "listing_title": "3BHK Flat in Patia",
  "city": "Bhubaneswar",
  "owner_name": "Dibyalochan",
  "owner_mobile": "9876543210",
  "owner_role": "OWNER",
  "base_amount": 399.00,
  "gst_rate": "0%",
  "gst_amount": 0.0,
  "total_amount": 399.00,
  "plan_name": "Owner Verified Tag Pack",
  "verification_fee_paid": false,
  "existing_payment_link": ""
}
```

---

### 3. Admin Generate Payment Link
#### `POST /api/listings/admin/properties/<listing_id>/generate-verification-payment/`
**Headers:** `Authorization: Bearer <admin_token>`
**Body:**
```json
{
  "note": "Approved for on-site physical verification"
}
```
**Response:**
```json
{
  "success": true,
  "message": "Verification payment link generated successfully.",
  "listing_id": "LST2109260084",
  "payment_link": "https://rzp.io/i/c29330b7",
  "amount": 399.00,
  "base_amount": 399.00,
  "gst_amount": 0.0
}
```

---

### 4. Verify Payment Confirmation
#### `POST /api/listings/properties/<listing_id>/verify-verification-payment/`
**Headers:** `Authorization: Bearer <owner_token>`
**Body:** `{ "razorpay_payment_id": "pay_xyz", "razorpay_signature": "..." }`
Marks `verification_fee_paid = True` and transitions status to `pending_inspection`.

---

### 5. Book Inspection Slot (With Auto-Assignment & Fix 2 Fallback)
#### `POST /api/listings/properties/<listing_id>/book-inspection-slot/`
**Headers:** `Authorization: Bearer <owner_token>`
**Prerequisite:** `verification_fee_paid` must be `True`. If unpaid, returns `400 Bad Request`.

**Body:**
```json
{
  "scheduled_datetime": "2026-09-24T10:00:00Z",
  "slot_start": "2026-09-24T10:00:00Z",
  "slot_end": "2026-09-24T11:00:00Z",
  "remarks": "Morning visit preferred"
}
```
**Success Response (Agent Available in City):**
```json
{
  "success": true,
  "message": "Inspection slot booked for 24 Sep, 10:00 AM! Field Agent Suresh has been assigned.",
  "slot_id": 12,
  "agent_assigned": true,
  "agent": {
    "id": 5,
    "name": "Suresh Agent",
    "mobile_number": "9123456780"
  },
  "verification_status": "assigned",
  "scheduled_datetime": "2026-09-24T10:00:00Z"
}
```

**Success Response (Fix 2: No Agent Available in City):**
```json
{
  "success": true,
  "message": "Inspection slot booked for 24 Sep, 10:00 AM! Our team is reviewing agent schedules and will confirm your assigned agent shortly.",
  "slot_id": 13,
  "agent_assigned": false,
  "agent": null,
  "verification_status": "pending_inspection",
  "scheduled_datetime": "2026-09-24T10:00:00Z"
}
```

---

### 6. Reschedule Inspection Slot (2-Hour Policy & Past Slot Recovery)
#### `POST /api/listings/properties/<listing_id>/reschedule-inspection-slot/`
**Headers:** `Authorization: Bearer <owner_token>`
**Rule:** 
- **Upcoming appointments:** Rescheduling is strictly blocked within 2 hours of the appointment (`400 Bad Request`).
- **Past missed appointments:** If a previous appointment has passed without completion (e.g. agent or owner missed the slot), the owner is free to self-reschedule to a future slot. Completed/verified inspections cannot be rescheduled.

**Body:**
```json
{
  "scheduled_datetime": "2026-09-25T14:00:00Z",
  "remarks": "Moved to afternoon slot"
}
```
**Response:**
```json
{
  "success": true,
  "message": "Inspection rescheduled from 24 Sep, 10:00 AM to 25 Sep, 02:00 PM. Field Agent Suresh is confirmed.",
  "agent_assigned": true,
  "agent": { "id": 5, "name": "Suresh Agent", "mobile_number": "9123456780" },
  "verification_status": "assigned",
  "scheduled_datetime": "2026-09-25T14:00:00Z"
}
```

---

### 7. Cancel / Opt-Out of Verification Request
#### `POST /api/listings/properties/<listing_id>/cancel-verification-request/`
**Headers:** `Authorization: Bearer <owner_token>`
**Purpose:** Allows property owners to cancel their pending physical verification request at any point before completion (e.g., if they no longer want to wait for on-site inspection or wish to publish immediately as a standard listing).

**Behavior:**
- Automatically cancels any booked/pending `InspectionSlot`.
- Resets `request_verified_tag = False` and `verification_status = "unverified"`.
- Dispatches in-app notification confirming cancellation.
- Immediately transitions the property action section to `CHOOSE_PLAN`, unlocking standard plan activation.

**Request:** `POST` with empty body `{}`

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Physical verification request has been cancelled. You can now proceed to select a subscription plan and publish your listing as a standard unverified property.",
  "listing_id": "LST2407260001",
  "request_verified_tag": false,
  "verification_status": "unverified",
  "next_action": "CHOOSE_PLAN",
  "activate_plan_url": "/api/listings/properties/LST2407260001/activate-plan/"
}
```

---

### 8. Field Agent / Admin Reject Verification
#### `POST /api/agent/properties/<listing_id>/reject-verification/`
*(Alias: `POST /api/listings/agent/properties/<listing_id>/reject-verification/`)*
**Headers:** `Authorization: Bearer <agent_or_admin_token>`
**Purpose:** Enables field agents (or platform admins) to officially fail/reject on-site physical verification when property grounds are disputed, fake, non-existent, or owner refuses cooperation.

**Behavior:**
- Requires a mandatory `"reason"` or `"rejection_reason"`.
- Cancels assigned inspection slot and records rejection remarks on the checklist.
- Sets `verification_status = "unverified"`, `request_verified_tag = False`, and stores `rejection_reason`.
- Dispatches alert notifications to both the property owner and admin team.
- Allows the owner to proceed with standard listing activation or make revisions.

**Body:**
```json
{
  "reason": "Site boundaries are currently in dispute and physical landmark does not match uploaded photos."
}
```

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Physical verification has been marked as rejected. The owner and admin have been notified.",
  "listing_id": "LST2407260001",
  "verification_status": "unverified",
  "request_verified_tag": false,
  "rejection_reason": "Site boundaries are currently in dispute and physical landmark does not match uploaded photos."
}
```

---

## 9. Universal "Advertise with Us" & Guaranteed Calendar Slot-Booking System

CityNest provides a universal **"Advertise with us"** guaranteed calendar slot-booking flow across all user roles (**Owner, Builder, Builder Agent, and Service Provider**). Advertisers choose exact calendar run dates and are guaranteed live placement on the platform for their selected duration upon payment.

---

### Key Architectural Pillars

1. **Guaranteed Calendar Slot Booking**:
   - Replaces uncertain waitlist queues with deterministic slot reservations.
   - Max slot capacity is admin-configured (default: 6 concurrent banners).
   - Concurrency respects geo-targeting: campaigns targeting **"All Cities"** consume 1 slot globally across all cities, while local campaigns consume 1 slot within their specific `target_city`.

2. **15-Minute Checkout Hold**:
   - When a user enters checkout or selects a plan, a 15-minute thread-safe reservation hold (`BannerCheckoutHold`) is placed on all dates in the campaign range.
   - Prevents double-booking collisions while the user completes payment on Razorpay.
   - Auto-expires after 15 minutes if payment is abandoned, or can be explicitly released via `DELETE /api/advertise/checkout-hold/`.

3. **48-Hour Approval Window & Countdown**:
   - When Admin approves an ad request, an approval countdown timer (`approval_expires_at = approved_at + 48 hours`) begins.
   - The user is notified with an exact payment validity deadline.
   - If unpaid after 48 hours, the request transitions to `EXPIRED` and reserved dates are released.

4. **Multi-Day Continuous Duration Pre-Validation**:
   - When an ad request or plan is submitted with `start_date` and `duration_days`, every single day from `start_date` to `end_date = start_date + duration_days - 1` is pre-validated for slot availability (`booked_slots + hold_slots < max_slots`).
   - If any day in the range is fully booked, the booking is rejected upfront with date conflict details.

5. **Date-Lapse on Revision Resubmit**:
   - If an admin requests changes (`NEEDS_REVISION`) and the advertiser's requested `start_date` passes before resubmission, the backend automatically clears the lapsed dates and prompts the user to select fresh available dates.

6. **Scheduled vs. Live Campaign States**:
   - **Live Campaign (`start_date <= today`)**: Campaign is marked active (`is_active=True`, status `"Live"`) and served immediately on buyer home page sliders.
   - **Scheduled Campaign (`start_date > today`)**: Campaign is saved with `is_active=False`, `is_scheduled=True`, and appears on dashboards as `"Scheduled (Starts {date})"`. Activates automatically when `start_date` arrives.

7. **Admin Date Synchronization**:
   - When an admin modifies `start_date`, `end_date`, `target_city`, or `target_locality` on `PropertyRequest`, changes automatically synchronize with the linked `BannerCampaign`.

8. **Slot Downscale Protection**:
   - If an admin reduces the system slot capacity (e.g., from 6 to 4), existing approved and paid campaigns retain their `APPROVED` status (with `queue_status = QUEUED`), preventing unfair demotion to waitlisted status.

9. **Slot Release on Refund & Webhook Safety Net**:
   - If an admin processes a refund or Razorpay fires `payment.refunded` / `refund.processed`, the `PropertyRequest` is cancelled and `BannerCampaign.is_active` is set to `False`, immediately freeing the calendar slots for other advertisers.

10. **Campaign Completion Performance Notification**:
    - When a banner campaign completes its run (`end_date < today`), the daily queue sync automatically sends the advertiser an in-app and push notification summarizing campaign performance: total impressions, clicks, CTR, and a direct one-click re-booking link.

---

### Endpoints Overview

| Method | Endpoint | Role / Access | Description |
|---|---|---|---|
| `GET` | `/api/property-requests/plans/` | Public / Authenticated | Retrieve active advertising / post plans (`POST_PLAN`) |
| `GET` | `/api/property-requests/calendar-availability/` | Public / Authenticated | Query daily slot availability, capacity, holds & continuous date availability |
| `POST` | `/api/advertise/checkout-hold/` | Authenticated | Acquire 15-minute temporary reservation lock before payment |
| `DELETE` | `/api/advertise/checkout-hold/` | Authenticated | Explicitly release 15-minute temporary checkout hold |
| `POST` | `/api/listings/admin/property-requests/` | Authenticated | Submit an "Advertise with us" ad request with preferred dates |
| `GET` | `/api/property-requests/` *(or `/my/`)* | Authenticated User | Submitter views their submitted ad requests, live/scheduled status, and banner stats |
| `GET` | `/api/property-requests/<id>/` | Submitter or Admin | Retrieve individual ad request details and linked banner details |
| `GET` | `/api/property-requests/<id>/payment-page/` | Submitter / Admin | Post-approval checkout page with 48-hr timer countdown |
| `POST` | `/api/property-requests/<id>/select-plan/` | Submitter | Select plan, lock dates, create Razorpay order & acquire hold |
| `POST` | `/api/property-requests/<id>/verify-payment/` | Submitter / Admin | Verify Razorpay payment signature, schedule campaign, and notify user |
| `POST` | `/api/property-requests/<id>/resubmit/` | Submitter | Resubmit ad after admin revision (resets lapsed dates) |
| `POST` | `/api/property-requests/<id>/cancel/` | Submitter | Cancel ad request, release booked slot / hold, and trigger refund |
| `PATCH` | `/api/listings/admin/property-requests/<id>/status/` | Admin Only | Update request status (`approved`, `rejected`, `needs_revision`) |
| `PATCH` | `/api/listings/admin/property-requests/<id>/` | Admin Only | Update ad fields; automatically syncs linked `BannerCampaign` dates |
| `GET/POST` | `/api/listings/admin/property-requests/<id>/create-banner/` | Admin Only | Pre-fill banner data / Publish ad directly into `BannerCampaign` |
| `GET` | `/api/content/banners/active/` | Public / Authenticated | Public buyer homepage slider (max 6 active banners, marked with `isOwn`) |
| `GET` | `/api/content/banners/my/` | Authenticated User | Advertiser dashboard of placed banners with views, clicks, and CTR |

*(Role-specific aliases available at `/api/owner/advertise/`, `/api/builder/advertise/`, `/api/builder-agent/advertise/`, `/api/service-providers/advertise/`)*

---

### Step 1: Browse Available Plans & Calendar Availability

#### 1.1 Browse Advertising Plans
#### `GET /api/property-requests/plans/`
*(Aliases: `/api/advertise/plans/`, `/api/builder/advertise/plans/`, `/api/builder-agent/advertise/plans/`, `/api/service-providers/advertise/plans/`)*
Returns active advertising / post plans (`POST_PLAN`). Automatically prioritizes owner's personalized discount plans at the top (if assigned by Admin) and omits other users' private plans.

**Response `200 OK`:**
```json
[
  {
    "id": 1,
    "name": "Featured 15-Day Boost",
    "code": "adv-15-days",
    "plan_type": "POST_PLAN",
    "role_type": "ALL",
    "price": "2999.00",
    "duration_days": 15,
    "max_listings": 1,
    "features": ["15-Day Guaranteed Home Hero Banner", "Real-Time Click Analytics", "Target City Customization"]
  },
  {
    "id": 2,
    "name": "Premium 30-Day Campaign",
    "code": "adv-30-days",
    "plan_type": "POST_PLAN",
    "role_type": "ALL",
    "price": "4999.00",
    "duration_days": 30,
    "max_listings": 1,
    "features": ["30-Day Guaranteed Home Hero Banner", "High Priority Slot", "Detailed Performance Report"]
  }
]
```

#### 1.2 Check Calendar Slot Availability
#### `GET /api/property-requests/calendar-availability/`
*(Aliases: `/api/advertise/calendar-availability/`, `/api/content/banners/calendar-availability/`)*

**Query Parameters:**
- `month` (optional, 1–12, default: current month)
- `year` (optional, default: current year)
- `city` (optional, filter for city-specific slots; defaults to `"All Cities"`)
- `placement` (optional, defaults to `"HOMEPAGE_HERO"`)
- `duration` (optional integer, e.g. `15`; when passed, checks continuous availability starting from each date)

**Response `200 OK`:**
```json
{
  "year": 2026,
  "month": 11,
  "max_slots": 6,
  "city": "Bhubaneswar",
  "placement": "HOMEPAGE_HERO",
  "duration_checked": 15,
  "availability": {
    "2026-11-20": {
      "active_campaigns": 3,
      "active_holds": 1,
      "total_occupied": 4,
      "available_slots": 2,
      "is_available": true,
      "can_book_continuous_duration": true
    },
    "2026-11-21": {
      "active_campaigns": 5,
      "active_holds": 1,
      "total_occupied": 6,
      "available_slots": 0,
      "is_available": false,
      "can_book_continuous_duration": false
    }
  }
}
```

---

### Step 2: User Submits "Advertise with Us" Ad Request
#### `POST /api/listings/admin/property-requests/`
*(Aliases: `/api/advertise/`, `/api/post-property/`, `/api/builder/advertise/`, `/api/service-providers/advertise/`)*

**Request Body (Multipart / JSON):**
```json
{
  "postType": "builder",
  "title": "Aman Green Villas Phase 1",
  "description": "Luxurious duplex villas in Patia with clubhouse and swimming pool.",
  "targetCity": "Bhubaneswar",
  "targetLocality": "Patia",
  "startDate": "2026-11-25",
  "durationDays": 15,
  "planId": 1,
  "agreeToTerms": true,
  "images": ["<file>"]
}
```

**System Behavior:**
1. Validates that requested `startDate` is not in the past.
2. Performs multi-day continuous duration check for every day in the range `[startDate, startDate + durationDays - 1]`.
3. If available, records `PropertyRequest` with `status = "pending"`, `payment_status = "unpaid"`.
4. Dispatches in-app notification to all platform Admins for moderation.

**Response `201 Created`:**
```json
{
  "success": true,
  "message": "Property request created successfully.",
  "request": {
    "requestId": "PR-2026-0029",
    "title": "Aman Green Villas Phase 1",
    "status": "pending",
    "paymentStatus": "unpaid",
    "startDate": "2026-11-25",
    "durationDays": 15,
    "endDate": "2026-12-09",
    "isCoveredBySubscription": false,
    "requiresPayment": true
  }
}
```

---

### Step 3: Admin Review & Moderation
#### `PATCH /api/listings/admin/property-requests/<request_id>/status/`

**Request Body:**
```json
{
  "action": "APPROVE",
  "admin_comment": "Creative and targeting approved."
}
```
*(Accepted actions: `APPROVE`, `REJECT`, `NEEDS_REVISION`)*

**System Actions on `APPROVE`:**
1. Sets `status = "approved"`, `approved_at = timezone.now()`.
2. Computes `approval_expires_at = approved_at + 48 hours`.
3. Dispatches high-priority in-app notification to the advertiser:
   > *"Advertisement Approved! 🎉 Your ad has been approved. Please select an advertising plan within 48 hours to complete publication and lock your calendar slot."*
4. Links action URL: `/property-requests/<request_id>/payment-page/`.

---

### Step 4: 48-Hour Approval Countdown & Payment Page
#### `GET /api/property-requests/<request_id>/payment-page/`

Advertiser views their approved ad checkout details with live countdown timer.

**Response `200 OK`:**
```json
{
  "requestId": "PR-2026-0029",
  "title": "Aman Green Villas Phase 1",
  "status": "approved",
  "paymentStatus": "unpaid",
  "approvedAt": "2026-11-17T10:00:00Z",
  "approvalExpiresAt": "2026-11-19T10:00:00Z",
  "isApprovalExpired": false,
  "secondsRemaining": 172800,
  "startDate": "2026-11-25",
  "durationDays": 15,
  "endDate": "2026-12-09",
  "targetCity": "Bhubaneswar",
  "selectedPlan": {
    "id": 1,
    "name": "Featured 15-Day Boost",
    "price": "2999.00",
    "durationDays": 15
  },
  "availablePlans": [...]
}
```

---

### Step 5: Acquire Checkout Hold & Select Plan

#### 5.1 Standalone Checkout Hold (Optional Pre-Checkout Lock)
#### `POST /api/advertise/checkout-hold/`
*(Alias: `/api/content/banners/checkout-hold/`)*

**Request Body:**
```json
{
  "start_date": "2026-11-25",
  "duration_days": 15,
  "city": "Bhubaneswar",
  "placement": "HOMEPAGE_HERO"
}
```

**Response `201 Created`:**
```json
{
  "success": true,
  "message": "Checkout hold acquired for 15 minutes.",
  "hold_id": "chold_a8f921d30",
  "expires_at": "2026-11-17T10:15:00Z",
  "duration_days": 15
}
```

#### Explicit Hold Release
#### `DELETE /api/advertise/checkout-hold/`
**Request Body:** `{"hold_id": "chold_a8f921d30"}`
**Response `200 OK`:** `{"success": true, "message": "Checkout hold released."}`

#### 5.2 Select Plan & Initiate Razorpay Order
#### `POST /api/property-requests/<request_id>/select-plan/`

**Request Body:**
```json
{
  "plan_id": 1,
  "start_date": "2026-11-25"
}
```

**System Actions:**
1. Validates `approval_expires_at`: rejects if 48-hour approval window has expired.
2. Acquires thread-safe 15-minute checkout hold for the entire date range.
3. Locks `start_date`, `duration_days`, and computed `end_date` onto the `PropertyRequest`.
4. Creates a Razorpay Order and returns checkout credentials.

**Response `200 OK`:**
```json
{
  "success": true,
  "orderId": "order_RzpAdvertise99123",
  "amount": 2999.00,
  "currency": "INR",
  "keyId": "rzp_test_key123",
  "holdExpiresAt": "2026-11-17T10:15:00Z",
  "campaignDates": {
    "startDate": "2026-11-25",
    "endDate": "2026-12-09",
    "durationDays": 15
  }
}
```

---

### Step 6: Verify Payment & Automatic Campaign Scheduling
#### `POST /api/property-requests/<request_id>/verify-payment/`

**Request Body:**
```json
{
  "razorpay_order_id": "order_RzpAdvertise99123",
  "razorpay_payment_id": "pay_RzpAdvSuccess456",
  "razorpay_signature": "d38491...sha256hex"
}
```

**System Behavior & Scheduling Logic:**
1. Verifies HMAC-SHA256 signature with `RAZORPAY_KEY_SECRET`.
2. Marks transaction `status = SUCCESS` and property request `payment_status = "paid"`.
3. Calls `auto_schedule_banner_campaign(property_request)`:
   - Releases the temporary checkout hold.
   - Calculates exact inclusive end date: `end_date = start_date + timedelta(days=max(0, duration - 1))`.
   - **Case A: `start_date <= today` (Immediate Run)**:
     - Sets `BannerCampaign.is_active = True`.
     - Links banner to request (`bannerCampaignId`).
     - Dispatches notification: *"Your Ad is Now LIVE! 🎉"*
   - **Case B: `start_date > today` (Future Guaranteed Run)**:
     - Sets `BannerCampaign.is_active = False` (pre-booked for calendar start).
     - Marks request status as `"Scheduled"` (`is_scheduled = True`).
     - Dispatches notification: *"Your Advertisement is Scheduled! 📅 (Starts on 2026-11-25 for 15 days)"*.
4. Dispatches advertiser confirmation via `Payments/signals.py` (`fulfill_service`):
   > *"Payment Confirmed & Ad Scheduled! 📅 We have received your payment for Ad Request #PR-2026-0029. Your banner has been scheduled."*

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Payment verified! Your banner advertisement has been successfully scheduled.",
  "requestId": "PR-2026-0029",
  "status": "approved",
  "paymentStatus": "paid",
  "isScheduled": true,
  "isBannerPosted": true,
  "bannerCampaignId": 42,
  "scheduledStartDate": "2026-11-25",
  "endDate": "2026-12-09"
}
```

---

### Step 7: Resubmit & Date-Lapse Handling
#### `POST /api/property-requests/<request_id>/resubmit/`

If Admin requested changes via `NEEDS_REVISION`:
- The advertiser updates ad title, copy, or media.
- **Date-Lapse Safety Net**: If original `start_date <= today`, the backend automatically clears the expired dates (`start_date = None`, `duration_days = None`) and returns `dates_reset: true`.
- Transitions request back to `status = "pending"` for Admin re-moderation.

**Request Body (Multipart / JSON):**
```json
{
  "title": "Aman Green Luxury Villas - Updated",
  "description": "Updated specifications with swimming pool photos.",
  "start_date": "2026-12-01",
  "duration_days": 15
}
```

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Advertisement request resubmitted for admin review.",
  "request": {
    "requestId": "PR-2026-0029",
    "status": "pending",
    "startDate": "2026-12-01",
    "durationDays": 15
  }
}
```

---

### Step 8: Self-Cancellation & Refund Handling
#### `POST /api/property-requests/<request_id>/cancel/`

Advertiser can cancel their ad before the live campaign begins:
1. Replaces active checkout hold / calendar reservation immediately.
2. If paid: marks `payment_status = "refund_pending"` or initiates Razorpay refund.
3. Linked `BannerCampaign.is_active` set to `False`.
4. Advertisers receive notification confirming cancellation and refund.

**Response `200 OK`:**
```json
{
  "success": true,
  "message": "Advertisement request cancelled successfully. Calendar slot released."
}
```

---

### Step 9: Live & Scheduled Banner Dashboards

#### 9.1 Public Active Banner List
#### `GET /api/content/banners/active/?placement=HOMEPAGE_HERO&city=Bhubaneswar`
- Returns only **active** campaigns (`is_active = True`, `start_date <= today <= end_date`).
- Future scheduled banners are excluded until their `start_date` arrives.
- Automatically tags `isOwn: true` if the logged-in user owns the banner.

#### 9.2 Submitter "My Requests" Dashboard
#### `GET /api/property-requests/my/`
Returns request items decorated with:
- `isScheduled`: `true` when campaign has paid future dates.
- `scheduledStartDate`: `"2026-11-25"`.
- `status`: `"Scheduled (Starts 2026-11-25)"` for clean user dashboard display.
- `bannerCampaign`: Full campaign stats object when banner is linked.

#### 9.3 Advertiser Banner Analytics Dashboard
#### `GET /api/content/banners/my/`
Returns performance analytics:
- `impressions_count` / `impressionsCount`
- `clicks_count` / `clicksCount`
- `ctr`: Click-through rate percentage (e.g. `4.2%`)

---

### Step 10: Ad & Banner Notifications and Signals Reference

The entire advertisement lifecycle is fully instrumented with Django signals, real-time In-App notifications, and FCM push alerts:

| Stage | Trigger / Signal | Recipient | Channel | Title & Action URL |
|---|---|---|---|---|
| **1. Ad Request Created** | `post_save` on `PropertyRequest` (`created=True`) | **Platform Admins** | In-App + Admin Webhook | *"New Ad Post Request Submitted"* &rarr; `/admin/property-requests/<id>` |
| **1b. Submission Receipt** | `post_save` on `PropertyRequest` (`created=True`) | **Submitter User** | In-App + FCM | *"Ad Request Submitted"* &rarr; `/property-requests/<id>` |
| **2a. Admin Moderation: Approved** | `PATCH /admin/property-requests/<id>/status/` (`action="APPROVE"`) | **Submitter User** | In-App (`APPROVAL`) + FCM | *"Advertisement Approved! 🎉"* (*"Valid for 48 hours to complete publication and lock calendar slot."*) &rarr; `/property-requests/<id>/payment-page/` |
| **2b. Admin Moderation: Revision** | `PATCH /admin/property-requests/<id>/status/` (`action="NEEDS_REVISION"`) | **Submitter User** | In-App (`SYSTEM`) + FCM | *"Action Required: Revision on Ad ⚠️"* (*"Please update ad details."*) &rarr; `/property-requests/<id>/resubmit/` |
| **2c. Admin Moderation: Rejected** | `PATCH /admin/property-requests/<id>/status/` (`action="REJECT"`) | **Submitter User** | In-App (`SYSTEM`) + FCM | *"Advertisement Rejected"* &rarr; `/property-requests/<id>` |
| **3a. Payment Verified (Signal)** | `fulfill_service` in `Payments/signals.py` | **Submitter User** | In-App (`PAYMENT`) | *"Payment Confirmed & Ad Scheduled! 📅"* (*"We have received your payment for Ad Request #... Banner scheduled."*) &rarr; `/my-ads` |
| **3b. Payment Verified (Admin Alert)** | `PropertyRequestVerifyPaymentView` | **Platform Admins** | In-App (`PAYMENT`) | *"Ad Request Payment Verified!"* &rarr; `/admin/property-requests/<id>` |
| **4a. Banner Goes Live Now** | `auto_schedule_banner_campaign` (`start_date <= today`) | **Submitter User** | In-App (`APPROVAL`) + FCM | *"Your Ad is Now LIVE! 🎉"* (*"Congratulations! Your ad is live on the Buyer Home Page for the next {N} days."*) &rarr; `/my-ads` |
| **4b. Banner Scheduled for Future** | `auto_schedule_banner_campaign` (`start_date > today`) | **Submitter User** | In-App (`APPROVAL`) + FCM | *"Your Advertisement is Scheduled! 📅"* (*"Your banner has been locked for {start_date} for {N} days."*) &rarr; `/my-ads` |
| **5. User Self-Cancellation** | `POST /api/property-requests/<id>/cancel/` | **Submitter User** | In-App (`SYSTEM`) | *"Ad Cancelled & Refund Initiated"* (*"Calendar slot released."*) &rarr; `/my-ads` |
| **6. Refund Webhook / Admin Refund** | `RazorpayWebhookView` (`refund.processed` / `payment.refunded`) or Admin Refund | **System / Submitter** | In-App (`PAYMENT`) | *"Ad Request Cancelled on Refund"* (Automatically deactivates banner & releases calendar dates) |
| **7. Campaign Completion Analytics** | Daily sync in `ContentManagement/queue_services.py` (`end_date < today`) | **Submitter User** | In-App (`ANALYTICS`) + FCM | *"Your Advertisement Campaign has Ended! 📊"* (*"Total views: {impressions}, Clicks: {clicks}, CTR: {ctr}%. Click to book your next slot."*) &rarr; `/advertise` |

---

## 11. Owner Property Listing Lifecycle, Post-Approval Monetization & Renewal Matrix

This lifecycle implements **Upfront Plan Commitment & Post-Approval Payment Checkout**.
Owners fill the property specifications and media, select their intended subscription plan right after the form, and submit the listing along with their chosen plan (`selected_plan_id`) to Admin for review. Verification happens first. Upon admin approval, the owner is alerted in real time and directed to a dedicated **Payment Page** showing their pre-selected plan (with **no plan change option permitted**) to complete payment and publish their listing live.

---

### 11.1 End-to-End Workflow Architecture

```text
[Owner Registers / Logs in]
            │
            ▼
[Checks KYC Status] ──(If require_kyc_for_listing = true & KYC unverified)──► [Block submission: Prompt KYC]
            │
            ▼
[Fills Property Specs & Uploads Media (Steps 1–4)]
            │
            ▼
[Step 5: Select Subscription Plan from Catalog]
(Owner selects Free Trial, Standard, or Premium Pack)
            │
            ▼
[Submits Property with selectedPlanId] (POST /api/listings/properties/)
            │
            ├─ moderation_status: "pending"
            ├─ payment_status: "pending"
            ├─ requires_payment: true
            ├─ selected_plan: Plan #X (₹499)
            └─ is_active: false
            │
            ▼
[Admin Review Queue] ──► Admin Approves (PATCH .../status/ {"moderation_status": "approved"})
            │ Optional Admin Override: {"override_price": 699.00, "override_reason": "Telesales discount"}
            │ OR attach a user-specific custom plan: {"override_plan_id": <custom_id>}
            │ OR remove existing override: {"action": "REMOVE_OVERRIDE"} / {"remove_override": true}
            │ (Note: Cannot override already paid or quota-activated listings; override plans cannot be renewed)
            │
            ├─ In-App Notification & FCM sent to Owner:
            │  "Admin approved your listing! Make payment for [Plan Name] to go live"
            └─ Listing action_section transitions to type: "MAKE_PAYMENT" (can_change_plan: false)
            │
            ▼
[Owner Opens Post-Approval Payment Page: GET /api/listings/properties/<id>/payment-page/]
Shows: Property Summary + Locked Selected Plan Details + [Make Payment to Go Live]
• If Admin applied an override:
  - original_plan: Shows crossed-out original selection (e.g. ~~₹999~~)
  - payable_plan: Highlights new discounted/override deal (e.g. ₹699, "You Save ₹300")
  - amount_due: Charges exact override price (₹699)
• Plan cannot be changed by the owner — strictly locked to the approved plan/override
            │
            ├─────────────────────────────────────────┬────────────────────────────────────────┐
            │ Case A: Free Trial Plan                 │ Case B: Paid Plan                      │ Case C: Active Pack Slot
            ▼                                         ▼                                        ▼
POST .../activate-plan/                   POST .../activate-plan/                  POST .../activate-plan/
{} (auto-uses selected_plan)              {} (auto-uses selected_plan)             {"use_existing_pack": true}
            │                                         │                                        │
[Validates Dynamic Trial Limits]          [Creates Razorpay Order]                 [Deducts 1 pack slot]
(enforce_one_time_free_trial: max claims) (order_id, amount, currency)            [Activates listing]
            │                                         │                                        │
            │                                         ▼                                        │
            │                             [Owner Pays on Razorpay Modal]                       │
            │                                         │                                        │
            │                                         ▼                                        │
            │                             POST .../verify-plan-payment/                        │
            │                             (signature verified, sub activated)                  │
            │                                         │                                        │
            └─────────────────────────────────────────┴────────────────────────────────────────┘
                                                      │
                                                      ▼
                                       [Property Published Live 🎉]
                                       ├─ is_active: true
                                       ├─ status: "published"
                                       ├─ payment_status: "paid"
                                       └─ expires_at: now + plan.duration_days (e.g. 30 days)
                                                      │
                                                      ▼
                     [Background Task: check_expiring_listings_and_notify_task]
                     ├─ T-7, T-3, T-1 days: Sends Renewal Reminders (Configurable)
                     └─ Expired (T=0): Deactivates (is_active=false, status="expired")
                                                      │
                                                      ▼
                                       [Non-Destructive Renewal]
                                       POST /api/listings/properties/<id>/renew/
                                       expires_at = max(expires_at, now) + renewal_days
```

---

### 11.2 Dynamic Admin Configuration API

All lifecycle settings are **100% dynamic** and governed by `ListingLifecycleConfig`. Admins can toggle KYC requirements, free trial policies, and renewal intervals instantly without code redeployments.

#### `GET /api/listings/admin/lifecycle-config/`
*(Alias: `/api/listings/lifecycle-config/`)*
* **Access**: Authenticated Admin (GET also readable by authenticated creators).
* **Response `200 OK`**:
```json
{
  "require_kyc_for_listing": true,
  "enforce_one_time_free_trial": true,
  "max_free_trial_claims_per_user": 1,
  "renewal_reminder_days": [7, 3, 1],
  "slot_expiry_alert_days": [7, 3, 1],
  "default_renewal_days": 30,
  "approval_validity_days": 14,
  "updated_at": "2026-10-12T12:00:00Z"
}
```

#### `PATCH /api/listings/admin/lifecycle-config/`
* **Access**: Platform Admins only.
* **Request Body**:
```json
{
  "require_kyc_for_listing": true,
  "enforce_one_time_free_trial": true,
  "max_free_trial_claims_per_user": 1,
  "renewal_reminder_days": [10, 5, 2],
  "default_renewal_days": 45,
  "approval_validity_days": 14
}
```

---

### 11.3 Owner Dashboard Tab Filtering

#### `GET /api/listings/properties/?tab=<tab_name>`
* **Access**: Property Owner / Creator.
* **Supported `tab` parameters**:
  - `pending_approval`: Draft submitted, awaiting admin review (`moderation_status="pending"`).
  - `approved_pending_payment`: Admin approved, awaiting owner plan selection (`moderation_status="approved"`, `requires_payment=True`).
  - `published`: Currently live on marketplace (`is_active=True`, `status="published"`).
  - `expired`: Visibility window ended (`expires_at < now` or `is_active=False` after expiry).
  - `rejected`: Admin rejected listing (`moderation_status="rejected"`).

Each property object returned includes computed lifecycle fields:
```json
{
  "listing_id": "CN-PROP-1042",
  "title": "Luxury 3BHK Apartment in Whitefield",
  "status": "pending",
  "moderation_status": "approved",
  "requires_payment": true,
  "payment_status": "pending",
  "is_active": false,
  "expires_at": null,
  "days_remaining": null,
  "is_expiring_soon": false,
  "is_approval_expired": false,
  "approval_validity_days": 14,
  "can_activate_plan": true,
  "can_renew": false
}
```

---

### 11.4 Step 1: Submitting Listing (No Upfront Payment)

#### `POST /api/listings/properties/`
* **Access**: Property Owner.
* **KYC Rule**: If `require_kyc_for_listing=true`, user must have `kyc_status="approved"` (or `is_verified=True`). Otherwise returns `403 Forbidden` (`{"error": "KYC verification is required before listing properties. Please complete your KYC verification."}`).
* **Behavior**: Owners can submit directly without supplying a `selectedPlanId`. The listing is placed in `pending_approval` state with `requires_payment=True` and `is_active=False`.

---

### 11.5 Step 2: Post-Approval Plan Activation

When Admin approves a listing, the owner navigates to their **`approved_pending_payment`** tab and clicks **"Choose Plan & Publish"**.

#### `POST /api/listings/properties/<listing_id>/activate-plan/`
* **Access**: Property Owner.

#### Scenario A: Claiming Free Trial Plan
```json
// POST /api/listings/properties/CN-PROP-1042/activate-plan/
{
  "plan_id": 1
}
```
* **Validation**:
  - Checks if user has already claimed the maximum allowed free trials (`max_free_trial_claims_per_user`).
  - If exceeded: returns `400 Bad Request` (`{"error": "You have already claimed the free listing plan. Please choose a paid plan."}`).
* **Success Response `200 OK`**:
```json
{
  "success": true,
  "message": "Free plan activated successfully. Your listing is now live!",
  "is_free": true,
  "listing": {
    "listing_id": "CN-PROP-1042",
    "status": "published",
    "is_active": true,
    "moderation_status": "approved",
    "payment_status": "paid",
    "requires_payment": false,
    "expires_at": "2026-11-11T12:00:00Z",
    "days_remaining": 30
  }
}
```

#### Scenario B: Paid Plan (Initiates Razorpay Order)
```json
// POST /api/listings/properties/CN-PROP-1042/activate-plan/
{
  "plan_id": 2
}
```
* **Success Response `200 OK`**:
```json
{
  "success": true,
  "requires_payment": true,
  "order_id": "order_RZP987654321",
  "amount": 999.00,
  "amount_in_paise": 99900,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_key123",
  "plan": {
    "id": 2,
    "name": "Standard Owner Pack",
    "price": 999.00,
    "duration_days": 30,
    "listing_limit": 1
  }
}
```

#### Scenario C: Multi-Pack Active Quota Reuse (₹0 Immediate Publishing)
When an owner already owns an active subscription pack with quota remaining (e.g. bought a 3-pack or 5-pack), they can publish their newly approved listing immediately using an available slot without going through Razorpay checkout again.
```json
// POST /api/listings/properties/CN-PROP-1042/activate-plan/
{
  "use_active_quota": true
}
// OR specify the plan ID matching their active pack:
// { "plan_id": 2 }
```
* **Success Response `200 OK`**:
```json
{
  "status": "published",
  "message": "Listing published successfully under your active '3-Property Pack' pack quota!",
  "listing_id": "CN-PROP-1042",
  "is_active": true,
  "expires_at": "2026-11-11T23:59:59Z",
  "slots_remaining": 2,
  "used_active_pack": true,
  "plan": {
    "id": 2,
    "name": "3-Property Pack",
    "price": 1999.0
  }
}
```

---

### 11.6 Step 3: Verifying Razorpay Plan Payment & Publishing

After the owner completes payment via the Razorpay checkout modal:

#### `POST /api/listings/properties/<listing_id>/verify-plan-payment/`
* **Access**: Property Owner.
* **Request Body**:
```json
{
  "razorpay_payment_id": "pay_987654321",
  "razorpay_order_id": "order_RZP987654321",
  "razorpay_signature": "98a76b54c321d...",
  "plan_id": 2
}
```
* **Behavior**:
  1. Validates Razorpay HMAC-SHA256 signature against `settings.RAZORPAY_KEY_SECRET`.
  2. Activates a `UserSubscription` with `listing_limit` and allocates 1 slot to this property (`remaining_listings = total_listings - 1`).
  3. Updates property: `is_active=True`, `status="published"`, `payment_status="paid"`, `requires_payment=False`.
  4. Sets `expires_at = now + plan.duration_days`.
* **Success Response `200 OK`**:
```json
{
  "success": true,
  "message": "Payment verified! Your listing is now published and live.",
  "listing": {
    "listing_id": "CN-PROP-1042",
    "status": "published",
    "is_active": true,
    "expires_at": "2026-11-11T12:00:00Z",
    "days_remaining": 30
  }
}
```

---

### 11.7 Step 4: Non-Destructive Listing Renewal Matrix (Approach 2)

Each listing possesses its **own independent visibility window**. Renewing an active listing extends its existing expiry time rather than resetting it from current timestamp:
$$\text{new\_expires\_at} = \max(\text{expires\_at}, \text{now}) + \text{renewal\_days}$$

#### Option A: Renewing via Existing Subscription Pack Quota
If the owner has remaining listing slots in an active multi-listing pack:
```json
// POST /api/listings/properties/CN-PROP-1042/renew/
{
  "use_active_quota": true
}
```
* **Behavior**: Deducts 1 slot from `active_subscription.remaining_listings` and extends the listing by `default_renewal_days` (default 30 days).

#### Option B: Renewing via Direct Payment (with Price Change Transparency)
If owner has no remaining slots or chooses direct payment:
```json
// POST /api/listings/properties/CN-PROP-1042/renew/
{}
```
* **Response `200 OK` (Payment Required)**:
```json
{
  "status": "payment_required",
  "listing_id": "CN-PROP-1042",
  "plan_id": 3,
  "plan_name": "Premium Tier",
  "renewal_days": 30,
  "amount": 2500.0,
  "previous_amount": 2000.0,
  "price_changed": true,
  "order": {
    "razorpay_order_id": "order_7890abcdef",
    "amount": 250000,
    "currency": "INR",
    "key_id": "rzp_test_..."
  }
}
```
* **Price Change Transparency**: If an admin adjusted plan prices since the original purchase, `current_price`/`amount` and `previous_price`/`previous_amount` are transparently returned along with `price_changed: true`. This information is also exposed in `PropertyReadSerializer` under `ret["renewal_info"]` and `ret["action"]["renewal_info"]`.

#### Confirming Renewal Payment:
#### `POST /api/listings/properties/<listing_id>/verify-renewal/`
* **Request Body**:
```json
{
  "razorpay_payment_id": "pay_renew_12345",
  "razorpay_order_id": "order_renew_67890",
  "razorpay_signature": "45bca87912...",
  "renewal_days": 30
}
```
* **Success Response `200 OK`**:
```json
{
  "success": true,
  "message": "Listing renewed successfully for 30 days.",
  "listing": {
    "listing_id": "CN-PROP-1042",
    "is_active": true,
    "expires_at": "2026-12-11T12:00:00Z",
    "days_remaining": 60
  },
  "invoice_number": "INV-202610-0042",
  "transaction_id": "TXN_987654321"
}
```

---

### 11.8 48-Hour Public Grace Period & Inquiries Handling

#### `GET /api/listings/properties/public/<listing_id>/`

* When a listing expires (`expires_at < now`), it is immediately removed from public search results (`is_active=False`).
* **Direct Links & SEO Preservation (48-Hour Grace Period)**:
  * For the first **48 hours after expiry**, direct page hits return **`HTTP 200 OK`** instead of `404 Not Found`.
  * Inquiries and direct contacts are paused to protect buyers from inactive deals:
  ```json
  {
    "listing_id": "CN-PROP-1042",
    "is_active": false,
    "in_grace_period": true,
    "inquiries_closed": true,
    "can_enquire": false,
    "grace_period_notice": "This listing recently expired and is currently under renewal. Inquiries are temporarily paused.",
    "similar_properties": [ ... ]
  }
  ```
  * Once more than 48 hours have elapsed without renewal, direct requests return **`HTTP 404 NOT FOUND`**.

---

### 11.9 Automated Scheduled Expiry & Renewal Reminders

A scheduled background Celery/cron task (`check_expiring_listings_and_notify_task` in `Listings/tasks.py`) runs periodically:
1. **Dynamic Expiry Reminders (Properties & Builder Projects)**: Inspects `ListingLifecycleConfig.renewal_reminder_days` (default: 7, 3, 1 days). Dispatches in-app notifications and FCM push notifications with urgent renewal action URLs (`/owner/properties/<id>/renew` or `/builder/projects/<id>/renew`).
2. **Pack Slot Expiry Alerts**: If an active multi-listing pack is nearing expiration, notifies the owner to utilize their remaining listing slots before the pack ends.
3. **Automated Expiry Handling**: Automatically deactivates expired listings and builder projects (`expires_at <= now`), setting `is_active=False` and sending expiration alerts.

---

### 11.9 Admin-to-Owner Listing Modification Workflow & Action Section

CityNest provides a KYC-styled review & modification cycle for property listings. When an admin flags inaccurate information, missing documents, or blurry photos:

#### 1. Admin Requests Modifications:
* **Endpoint**: `PATCH /api/listings/admin/properties/<listing_id>/status/` or `PATCH /api/listings/admin/properties/<listing_id>/`
* **Request Body**:
```json
{
  "action": "REQUEST_REVISION",
  "reason": "Please update carpet area from 1500 to 1800 sq ft and upload clearer hall photos.",
  "field_feedback": {
    "carpet_area": "Mismatched with floor plan",
    "photos": "Living room photo is low resolution"
  }
}
```
* **Effect**:
  - `moderation_status` is set to `"needs_revision"`.
  - `admin_message` and `admin_feedback` store the admin's remarks.
  - `is_active` is set to `false`.
  - `revision_requested_at` is stamped.
  - In-App Notification and FCM push notification dispatched to the listing owner.

#### 2. Owner Views Listings ("My Listings" Pending Tab):
* **Endpoint**: `GET /api/listings/properties/?status=pending`
* **Behavior**: Returns both `"pending"` and `"needs_revision"` listings so the owner sees revision requests alongside their other pending listings without having to switch tabs.
* **Response Item Action Section**:
```json
{
  "listing_id": "CN-PROP-1042",
  "listing_title": "Luxury Villa in Patia",
  "moderation_status": "needs_revision",
  "admin_remark": "Please update carpet area from 1500 to 1800 sq ft and upload clearer hall photos.",
  "admin_feedback": {
    "carpet_area": "Mismatched with floor plan",
    "photos": "Living room photo is low resolution"
  },
  "action_section": {
    "type": "REVISION_REQUESTED",
    "status": "needs_revision",
    "label": "Action Required: Modifications Requested",
    "badge_color": "warning",
    "remark": "Please update carpet area from 1500 to 1800 sq ft and upload clearer hall photos.",
    "admin_remark": "Please update carpet area from 1500 to 1800 sq ft and upload clearer hall photos.",
    "field_feedback": {
      "carpet_area": "Mismatched with floor plan",
      "photos": "Living room photo is low resolution"
    },
    "can_edit": true,
    "can_resubmit": true,
    "resubmit_url": "/api/listings/properties/CN-PROP-1042/resubmit/",
    "edit_url": "/owner/properties/CN-PROP-1042/edit"
  }
}
```

#### 3. Owner Corrects & Resubmits Listing:
* **Option A — Dedicated Resubmit Endpoint**: `POST /api/listings/properties/<listing_id>/resubmit/`
* **Option B — Update with Resubmit Flag**: `PATCH /api/listings/properties/<listing_id>/` with `"resubmit": true`
* **Effect**:
  - `moderation_status` is reset to `"pending"`.
  - `resubmitted_at` timestamp is updated.
  - Platform Admins receive an In-App Notification: *"Listing Resubmitted for Review"*.
  - Action label in owner dashboard updates to `"Resubmitted — Under Review"`.

---

### 11.10 Post-Approval Listing Lock (Approach B)

Once a property listing has been approved by the platform administrator (`moderation_status == "approved"`), **owners and non-admin creators are strictly locked from making modifications** to prevent fraud, bait-and-switch listings, and slot recycling:

#### 1. Enforcement on Edit Endpoints:
* If a non-admin owner attempts `PUT /api/listings/properties/<listing_id>/` or `PATCH /api/listings/properties/<listing_id>/` with any listing fields:
  * **Response `400 Bad Request`**:
    ```json
    {
      "detail": "Approved listings cannot be modified directly. Please contact support or admin for any changes."
    }
    ```
* If a non-admin owner attempts `DELETE /api/listings/properties/media/<media_id>/` on an approved listing:
  * **Response `400 Bad Request`**:
    ```json
    {
      "detail": "Photos cannot be removed from an approved listing. Please contact admin for changes."
    }
    ```

#### 2. Allowed Owner Actions:
* Activating a subscription plan (`POST .../activate-plan/`)
* Renewing the listing (`POST .../renew/`)
* Pausing or unpausing the listing (`POST .../toggle-status/`)
* Updating availability (`POST .../availability/` to mark sold/rented)

#### 3. Administrative Modifications:
* Platform Admins (`is_admin=True` or `role="ADMIN"`) retain full authority to modify approved listings via `PATCH /api/listings/admin/properties/<listing_id>/` or `PropertyDetailView`.

#### 4. Frontend Metadata:
* On all serialized responses for approved listings:
  * `"can_edit": false`
  * `"is_locked": true`
  * Under `action_section`:
    ```json
    {
      "can_edit": false,
      "is_locked": true
    }
    ```

---

### 11.11 Property Renewal Lifecycle, Dynamic Pricing & Grace Period

#### 1. 7-Day Renewal Window & Non-Destructive Extension
* **Endpoint:** `POST /api/listings/properties/<listing_id>/renew/`
* **Rule:** Renewals are strictly locked until $\le 7$ days remain before expiry. Attempts prior to the 7-day window return `400 Bad Request`.
* **Cumulative Extension:** When renewed, new expiry is calculated as $\max(\text{expires\_at}, \text{now}) + \text{renewal\_days}$ to preserve existing days.

#### 2. Dynamic Single Renewal Resolution (Solution 1)
* **Problem Solved:** When an owner or agent originally published under a multi-listing pack (e.g. 5 listings for ₹1,999) and later renews 1 single listing via direct checkout (quota exhausted or `use_quota: false`):
  * **Dynamic Catalog Resolution:** Automatically resolves an active single-item plan (`max_listings=1` or `POST_PLAN`) for that role (e.g. ₹499), returning `resolved_from_pack: true` and `amount: 499.0` instead of overcharging the entire pack price.
  * **Dynamic Unit Proration:** If enabled via `ListingLifecycleConfig.enable_dynamic_unit_renewal=True` or plan features (`{"dynamic_unit_pricing": true}`), calculates $\text{unit\_price} = \text{round}(\text{price} / \text{max\_listings}, 2)$ (e.g. ₹399.80) with `is_dynamic_unit_price: true`.
  * **Plan Selection Prompt:** If no plan is linked or an unlimited pack is used without single plans, returns `requires_plan_selection: true` with `available_plans` and HTTP 400.

**Renewal Order Response (`200 OK`):**
```json
{
  "status": "payment_required",
  "listing_id": "LST2309260012",
  "plan_id": 12,
  "plan_name": "Single Property Renewal",
  "renewal_days": 30,
  "amount": 499.0,
  "previous_amount": 1999.0,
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

#### 3. Override Plan Has No Renewal Rule & Auto-Cleanup
* **Rule:** Custom override/discount plans granted by an admin during listing or ad moderation are one-time launch deals and **cannot be renewed**.
* **Enforcement:** If a user attempts to renew a listing by selecting a custom override plan (`is_custom=True` or `target_user_id`), the renewal is rejected with `400 Bad Request`:
  `"Custom override plans cannot be renewed. Please select a standard subscription plan to renew."`
* **Auto-Cleanup:** When renewing via quota or any standard catalog plan, all override state (`is_plan_overridden = False`, `override_plan = None`, `override_price = None`, `override_reason = ""`) is automatically purged.

#### 4. Verification & GST Invoicing
* **Endpoint:** `POST /api/listings/properties/<listing_id>/verify-renewal/`
* Verifies Razorpay payment signature, marks transaction `SUCCESS`, generates invoice `INV-YYYYMM-XXXX`, extends listing expiry, and sends an in-app confirmation notification.

#### 4. 48-Hour Public Grace Period
* When a listing expires, `GET /api/listings/properties/public/<listing_id>/` returns `200 OK` for 48 hours with paused inquiries:
```json
{
  "in_grace_period": true,
  "inquiries_closed": true,
  "can_enquire": false,
  "grace_period_notice": "Inquiries for this listing are temporarily paused while the owner updates their listing status."
}
```
* After 48 hours, expired listings transition to 404 on the public marketplace.

---

## 12. Seamless Staging Edit Request System (Approach B: Zero Downtime)

### 12.1 Architecture & Workflow Overview
Once a property listing or advertisement is approved and published live, direct mutations via `PUT/PATCH` are blocked to prevent unauthorized alterations to platform standards, legal identity, and verified status.

Instead, owners and advertisers use **Approach B (Seamless Staging)**:
1. **Zero Downtime**: The existing approved property listing or banner campaign remains 100% active and searchable on the live marketplace while proposed changes are reviewed.
2. **Staging Storage**: Proposed modifications are stored in a dedicated `ListingEditRequest` record with an automated snapshot of the original values.
3. **Admin Diff Review**: Administrators review a visual side-by-side diff of proposed versus current field values.
4. **Single-Use Lifetime Policy**: An owner or advertiser is permitted to submit **only 1 edit request per listing or advertisement**.
5. **Admin Decisions**:
   - `APPROVE`: Merges whitelisted proposed changes directly into the live listing or advertisement record with zero downtime.
   - `REJECT`: Discards proposed modifications. The original live version continues to run without interruption.
   - `REQUEST_REVISION`: Instructs the owner to revise their draft changes while keeping the live listing active.
   - `RESET_QUOTA`: Administrative override that restores an owner's single edit request quota if an honest mistake occurred.

---

### 12.2 Whitelisted Editable Fields vs Protected System Fields

To eliminate mass-assignment vulnerabilities, the system strictly enforces field whitelists during submission and approval.

#### Allowed Property Listing Fields:
- `listing_title`, `description`
- `property_price`, `price_unit`, `if_negotiable`
- `maintenance_charges`, `security_deposit`
- `furnishing`, `noof_bhk`, `bathrooms`, `balconies`
- `floor_number`, `total_floors`
- `carpet_area`, `builtup_area`
- `facing_direction`, `parking_type`, `possession_status`
- `amenities`, `custom_amenities`, `share_mobile_number`
- `landmark`, `full_address`

#### Protected System Fields (Rejected with HTTP 400):
`is_active`, `expires_at`, `moderation_status`, `payment_status`, `requires_payment`, `verification_status`, `verification_fee_paid`, `is_featured`, `featured_until`, `selected_plan`, `user_subscription`, `override_plan`, `override_price`, `builder_project`.

#### Allowed Advertisement Fields:
- `title`, `description`
- `publication_date`, `city`, `locality`, `post_type`
- `submitter_name`, `submitter_phone`

---

### 12.3 Single-Use Policy & Lifecycle Flags

Every property listing and advertisement response exposes eligibility flags:
- `can_submit_edit_request` (`boolean`): `true` only if the listing is approved, no pending request exists, and no prior request was approved or rejected.
- `has_used_edit_request` (`boolean`): `true` if an edit request was ever submitted for this record.
- `active_edit_request` (`object` | `null`): The active in-flight request details (`change_id`, `status`, `proposed_changes`, `revision_notes`).

```text
[Live Approved Listing/Ad]
         │
         ▼
[can_submit_edit_request = true]
         │
         ▼ (Owner submits POST /edit-request/)
[Status: PENDING] ──► [can_submit_edit_request = false]
         │
         ├───────────────────────┬───────────────────────┬───────────────────────┐
         ▼                       ▼                       ▼                       ▼
     [APPROVE]               [REJECT]            [REQUEST_REVISION]           [CANCEL]
         │                       │                       │                       │
         ▼                       ▼                       ▼                       ▼
  [Merged Live]           [Original Live]         [Owner Revises]        [Owner Withdraws]
  [Quota Expended]        [Quota Expended]       [Resubmits Draft]       [Quota Restored!]
```

---

### 12.4 Owner Endpoints

#### 1. Check Edit Request Eligibility
* **Endpoint:** `GET /api/listings/properties/<listing_id>/edit-request/`
* **Access:** Property Owner / Admin
* **Response (`200 OK`):**
```json
{
  "has_active_request": false,
  "can_submit_edit_request": true,
  "has_used_edit_request": false,
  "reason": null,
  "edit_request": null
}
```

#### 2. Submit Proposed Changes (Single-Use)
* **Endpoint:** `POST /api/listings/properties/<listing_id>/edit-request/`
* **Access:** Property Owner
* **Payload:**
```json
{
  "proposed_changes": {
    "property_price": 5500000.0,
    "listing_title": "Grand Luxury 3BHK Penthouse in Patia",
    "description": "Renovated modular kitchen with panoramic views."
  },
  "owner_notes": "Added modular kitchen furnishings, updated price accordingly.",
  "proposed_photos": [
    "https://citynest-bucket.s3.amazonaws.com/properties/kitchen_upgraded.jpg"
  ]
}
```
* **Response (`201 Created`):**
```json
{
  "success": true,
  "message": "Proposed changes submitted for admin review. Your listing remains live on the platform with zero downtime.",
  "edit_request": {
    "change_id": "EDT-2026-4821",
    "target_type": "LISTING",
    "listingId": "OW26110001",
    "status": "PENDING",
    "diff": {
      "property_price": {
        "field": "property_price",
        "current": 5000000.0,
        "proposed": 5500000.0,
        "is_changed": true
      }
    }
  }
}
```

#### 3. Cancel In-Flight Edit Request (Restores Quota)
* **Endpoint:** `POST /api/listings/properties/<listing_id>/edit-request/cancel/`
* **Access:** Property Owner
* **Response (`200 OK`):**
```json
{
  "success": true,
  "message": "Edit request has been cancelled. Your single edit request quota has been restored.",
  "can_submit_edit_request": true
}
```

---

### 12.5 Advertisement Endpoints

* **Check Ad Edit:** `GET /api/listings/property-requests/<request_id>/edit-request/`
* **Submit Ad Edit:** `POST /api/listings/property-requests/<request_id>/edit-request/`
* **Cancel Ad Edit:** `POST /api/listings/property-requests/<request_id>/edit-request/cancel/`

**Automatic Campaign Duration & Creative Synchronization on Approval:**
- **Dynamic End-Date Sync:** When `publication_date` changes, the linked `BannerCampaign.start_date` is updated and `end_date` is automatically recalculated:
  $$\text{end\_date} = \text{start\_date} + \text{duration\_days}$$
  This preserves the full paid campaign duration (e.g. 30 days) and prevents date corruption.
- **Creative Sync:** If new artwork URLs or files are uploaded in `proposed_photos`, `BannerCampaign.banner_image` is updated upon admin approval.

---

### 12.6 Admin Review & Action Endpoints

#### 1. List All Change Requests
* **Endpoint:** `GET /api/listings/admin/edit-requests/?status=PENDING&target_type=LISTING`
* **Access:** Admin Only
* **Filters:** `status` (`PENDING`, `APPROVED`, `REJECTED`, `NEEDS_REVISION`, `CANCELLED`), `target_type` (`LISTING`, `ADVERTISEMENT`)

#### 2. View Change Request Detail with Visual Diff
* **Endpoint:** `GET /api/listings/admin/edit-requests/<change_id>/`
* **Access:** Admin Only
* **Response includes before/after comparison dictionary in `diff` key.**

#### 3. Process Review Action
* **Endpoint:** `POST /api/listings/admin/edit-requests/<change_id>/action/`
* **Access:** Admin Only
* **Concurrency Guard:** Protected by `select_for_update()`; blocks duplicate actions on finalized requests.

**Actions:**
1. **`APPROVE`**:
   ```json
   {
     "action": "APPROVE",
     "reason": "Verified renovation receipts and realistic market price."
   }
   ```
2. **`REJECT`**:
   ```json
   {
     "action": "REJECT",
     "reason": "Price exceeds permissible local valuation guidelines."
   }
   ```
3. **`REQUEST_REVISION`**:
   ```json
   {
     "action": "REQUEST_REVISION",
     "revision_notes": "Please provide realistic price below 60L and upload high-resolution kitchen photos."
   }
   ```
4. **`RESET_QUOTA`**:
   ```json
   {
     "action": "RESET_QUOTA",
     "reason": "Customer support authorized additional edit for owner typo correction."
   }
   ```

---

### 12.7 Edit Request Notification Matrix & Payload Architecture

All edit request lifecycle events are dispatched asynchronously via Celery (`async_dispatch_edit_request_notifications`) with automatic local fallback (`_safe_delay_edit_request`), powering multi-channel alerts across:
1. **FCM Mobile Push Notifications** (`send_fcm_notification`)
2. **Real-time Outgoing Webhooks** (`post_webhook`)
3. **In-App Notification Center** (`InAppNotification`)
4. **System Email Alerts** (`send_mail`)

| Trigger Event | Action / View | Recipient | Channels | Notification Type | Title / Summary |
|---|---|---|---|---|---|
| **1. Edit Request Submitted** | `POST .../edit-request/` | Platform Admins & Submitter | In-App + Webhook + Email | `edit_request_submitted` (`PROPERTY`) | *"Edit Request Submitted"* (Admins alerted; Submitter receives acknowledgment) |
| **2. Changes Approved** | `POST .../action/` (`APPROVE`) | Owner / Advertiser | In-App + FCM + Webhook + Email | `edit_request_approved` (`APPROVAL`) | *"Changes Approved & Published! 🎉"* (*"Your proposed changes are now LIVE on the platform."*) |
| **3. Changes Rejected** | `POST .../action/` (`REJECT`) | Owner / Advertiser | In-App + FCM + Webhook + Email | `edit_request_rejected` (`APPROVAL`) | *"Changes Request Not Approved"* (*"Your original approved listing continues to remain live as usual."*) |
| **4. Revision Requested** | `POST .../action/` (`REQUEST_REVISION`) | Owner / Advertiser | In-App + FCM + Webhook + Email | `edit_request_revision` (`PROPERTY`) | *"Revision Requested on Your Edit"* (*"Admin requested revisions: {notes}."*) |
| **5. Quota Reset** | `POST .../action/` (`RESET_QUOTA`) | Owner / Advertiser | In-App + FCM + Webhook + Email | `edit_request_quota_reset` (`SYSTEM`) | *"Edit Request Quota Reset"* (*"You may now submit a new change request."*) |
| **6. User Cancellation** | `POST .../edit-request/cancel/` | Submitter | In-App + FCM + Webhook | `edit_request_cancelled` (`SYSTEM`) | *"Edit Request Cancelled"* (*"Single edit request quota has been restored."*) |

#### Payload Schema Example (`edit_request_approved`):
```json
{
  "notification_type": "edit_request_approved",
  "change_id": "EDT-20261124-ABCD",
  "target_type": "LISTING",
  "target_id": 105,
  "title": "Changes Approved & Published! 🎉",
  "message": "Your proposed changes for 'Luxury 3BHK Apartment' have been approved by admin and are now LIVE on the platform under your existing plan.",
  "user_id": 42,
  "action_url": "/owner/properties/105"
}
```

