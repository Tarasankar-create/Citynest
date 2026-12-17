# 🏠 Buyer Portal & Dashboard API Documentation

The **BuyerPortal** module powers CityNest's Buyer experience, the Buyer Dashboard (`/buyer/dashboard`), custom saved searches with automated alerts, buyer requirement postings, preference configurations, recently viewed history, and live recommendation matching.

Base URL prefix: `/api/buyer/`  
Authentication: `Authorization: Bearer <JWT_ACCESS_TOKEN>` (unless otherwise specified)

---

## 1. Endpoints Overview

| Method | Endpoint | Auth Required | Description |
|---|---|---|---|
| `GET` | `/api/buyer/dashboard/` | Authenticated | **1-Call BFF Overview**: Consolidates user profile, activity metrics, contact credits, active subscription, top 5 enquiries, recently viewed listings, and preferences in one request. |
| `GET` | `/api/buyer/overview/` | Authenticated | Alias for `/api/buyer/dashboard/`. |
| `GET` | `/api/buyer/preferences/` | Authenticated | Retrieve buyer preferences (city, property types, budget preset, notification toggles). |
| `PUT` | `/api/buyer/preferences/` | Authenticated | Update buyer search presets and notification toggles (push, email, SMS). |
| `GET` | `/api/buyer/saved-searches/` | Authenticated | List all custom saved searches for the logged-in buyer. |
| `POST` | `/api/buyer/saved-searches/` | Authenticated | Save a new custom search filter with alert subscription. |
| `PATCH` | `/api/buyer/saved-searches/<id>/toggle-alert/` | Authenticated | 1-Click toggle to enable/disable notifications for a saved search. |
| `DELETE` | `/api/buyer/saved-searches/<id>/` | Authenticated | Delete a saved search filter. |
| `GET` | `/api/buyer/requirements/` | Authenticated | List all requirements posted by the logged-in buyer. |
| `POST` | `/api/buyer/requirements/` | Authenticated | Submit a new buyer requirement (*"Post Requirement"* form/modal). |
| `DELETE` | `/api/buyer/requirements/<id>/` | Authenticated | Close or delete a buyer requirement. |
| `GET` | `/api/buyer/recently-viewed/` | Authenticated | List recently viewed properties for the buyer. |
| `POST` | `/api/buyer/recently-viewed/` | Authenticated | Log a property view (`{ "listing_id": "..." }`). |
| `DELETE` | `/api/buyer/recently-viewed/clear/` | Authenticated | 1-Click clear all recently viewed history. |
| `GET` | `/api/buyer/recommendations/` | Authenticated | Live recommendation engine querying active database properties matching buyer preferences with match percentage badges. |

---

## 2. Consolidated Dashboard BFF API

### 2.1 Get Consolidated Buyer Overview
Fetches all dashboard components in **one single round-trip**, eliminating waterfall requests on page load.

```http
GET /api/buyer/dashboard/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "user": {
    "id": "BU0809260001",
    "name": "Rohan Mehra",
    "mobile": "9876543210",
    "email": "rohan@example.com",
    "city": "Bhubaneswar",
    "role": "BUYER",
    "is_verified": true
  },
  "stats": {
    "properties_viewed": 14,
    "propertiesViewed": 14,
    "enquiries_made": 3,
    "enquiriesMade": 3,
    "contacts_left": 999,
    "contactsLeft": 999,
    "contacts_total": 999,
    "contactsTotal": 999,
    "contacts_used": 3,
    "contactsUsed": 3,
    "is_unlimited": true,
    "isUnlimited": true,
    "shortlisted": 5,
    "shortlistedCount": 5
  },
  "subscription": {
    "has_active_subscription": false,
    "hasActiveSubscription": false,
    "plan_name": "Free Plan (Unlimited)",
    "planName": "Free Plan (Unlimited)",
    "active_plan_name": "Free Plan (Unlimited)",
    "pending_plan_name": "",
    "has_pending_plan": false,
    "has_pending_payment_link": false,
    "payment_link": "",
    "billing_cycle": "MONTHLY",
    "billingCycle": "MONTHLY",
    "days_remaining": 0,
    "daysRemaining": 0
  },
  "contact_credits": {
    "total": 999,
    "used": 3,
    "remaining": 999,
    "remaining_display": "Unlimited",
    "is_unlimited": true,
    "isUnlimited": true,
    "percentage_remaining": 100.0
  },
  "recent_enquiries": [
    {
      "id": 1,
      "property": "3 BHK Luxury Flat in Patia",
      "listing_id": "LST1209260001",
      "agent": "CityNest Support",
      "date": "2026-09-12",
      "status": "contacted"
    }
  ],
  "recently_viewed": [
    {
      "id": "LST1209260035",
      "listing_id": "LST1209260035",
      "title": "Modern Villa in Khandagiri",
      "price": "₹1.20 Cr",
      "location": "Khandagiri, Bhubaneswar",
      "type": "Villa",
      "bhk": "4 BHK",
      "image": "/media/properties/images/khandagiri.jpg",
      "viewedAt": "2 hours ago"
    }
  ],
  "preferences": {
    "id": 1,
    "defaultCity": "Bhubaneswar",
    "preferredPropertyTypes": ["Buy", "Commercial"],
    "budgetPreset": "1cr",
    "preferredLocalities": "Patia, Khandagiri, Saheed Nagar",
    "pushNotifications": true,
    "emailNotifications": true,
    "smsAlerts": false
  }
}
```

---

## 3. Buyer Preferences & Notification Toggles

### 3.1 Get Preferences
```http
GET /api/buyer/preferences/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "id": 1,
  "default_city": "Bhubaneswar",
  "defaultCity": "Bhubaneswar",
  "preferred_property_types": ["Buy"],
  "preferredPropertyTypes": ["Buy"],
  "budget_preset": "1cr",
  "budgetPreset": "1cr",
  "preferred_localities": "Patia, Khandagiri",
  "preferredLocalities": "Patia, Khandagiri",
  "push_notifications": true,
  "pushNotifications": true,
  "email_notifications": true,
  "emailNotifications": true,
  "sms_alerts": false,
  "smsAlerts": false,
  "updated_at": "2026-09-16T12:07:00Z"
}
```

### 3.2 Update Preferences
Accepts either snake_case or camelCase payload keys.

```http
PUT /api/buyer/preferences/
Authorization: Bearer <token>
Content-Type: application/json

{
  "defaultCity": "Bhubaneswar",
  "budgetPreset": "2cr",
  "preferredPropertyTypes": ["Buy", "Commercial"],
  "pushNotifications": true,
  "emailNotifications": true,
  "smsAlerts": true
}
```

#### Response (`200 OK`)
```json
{
  "message": "Preferences updated successfully.",
  "data": {
    "defaultCity": "Bhubaneswar",
    "budgetPreset": "2cr",
    "preferredPropertyTypes": ["Buy", "Commercial"],
    "pushNotifications": true,
    "emailNotifications": true,
    "smsAlerts": true
  }
}
```

---

## 4. Saved Searches & Alert Subscriptions

### 4.1 List Saved Searches
```http
GET /api/buyer/saved-searches/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
[
  {
    "id": 1,
    "name": "3 BHK in Patia under 1 Cr",
    "filters": {
      "city": "Bhubaneswar",
      "locality": "Patia",
      "bhk": "3 BHK",
      "max_price": 10000000
    },
    "filterSummary": "Patia | 3 BHK | Under ₹1.0 Cr",
    "notifications": true,
    "notificationsEnabled": true,
    "date": "2026-09-16"
  }
]
```

### 4.2 Save New Search
```http
POST /api/buyer/saved-searches/
Authorization: Bearer <token>
Content-Type: application/json

{
  "name": "Luxury Villas in Khandagiri",
  "filters": {
    "city": "Bhubaneswar",
    "locality": "Khandagiri",
    "property_type": "Villa",
    "max_price": 15000000
  },
  "notifications": true
}
```

#### Response (`201 Created`)
```json
{
  "message": "Search filter saved successfully.",
  "data": {
    "id": 2,
    "name": "Luxury Villas in Khandagiri",
    "filterSummary": "Khandagiri | Under ₹1.5 Cr",
    "notifications": true,
    "date": "2026-09-16"
  }
}
```

### 4.3 Toggle Search Alert
```http
PATCH /api/buyer/saved-searches/2/toggle-alert/
Authorization: Bearer <token>
Content-Type: application/json

{
  "notifications_enabled": false
}
```

#### Response (`200 OK`)
```json
{
  "message": "Notifications disabled.",
  "notifications_enabled": false,
  "notifications": false
}
```

### 4.4 Delete Saved Search
```http
DELETE /api/buyer/saved-searches/2/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "message": "Saved search removed successfully."
}
```

---

## 5. Post Requirement APIs

### 5.1 Submit Property Requirement
```http
POST /api/buyer/requirements/
Authorization: Bearer <token>
Content-Type: application/json

{
  "title": "Looking for 3 BHK flat in Patia",
  "property_type": "Buy",
  "city": "Bhubaneswar",
  "preferred_localities": "Patia, Infocity",
  "min_budget": 6500000,
  "max_budget": 9500000,
  "bhk": "3 BHK",
  "possession_timeline": "Immediate",
  "description": "Gated society with lift and covered parking required."
}
```

#### Response (`201 Created`)
```json
{
  "message": "Requirement posted successfully! Agents and property owners matching your criteria will be notified.",
  "data": {
    "id": 1,
    "title": "Looking for 3 BHK flat in Patia",
    "propertyType": "Buy",
    "city": "Bhubaneswar",
    "preferredLocalities": "Patia, Infocity",
    "minBudget": "6500000.00",
    "maxBudget": "9500000.00",
    "bhk": "3 BHK",
    "possessionTimeline": "Immediate",
    "description": "Gated society with lift and covered parking required.",
    "status": "active",
    "created_at": "2026-09-16T12:13:00Z"
  }
}
```

### 5.2 List Buyer's Requirements
```http
GET /api/buyer/requirements/
Authorization: Bearer <token>
```

### 5.3 Delete Requirement
```http
DELETE /api/buyer/requirements/1/
Authorization: Bearer <token>
```

---

## 6. Recently Viewed Properties

### 6.1 Record a Viewed Property
```http
POST /api/buyer/recently-viewed/
Authorization: Bearer <token>
Content-Type: application/json

{
  "listing_id": "LST1209260035"
}
```

### 6.2 Get Recently Viewed List
```http
GET /api/buyer/recently-viewed/
Authorization: Bearer <token>
```

### 6.3 Clear All Viewed History (1-Click)
```http
DELETE /api/buyer/recently-viewed/clear/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "message": "Recently viewed history cleared.",
  "cleared_count": 4
}
```

---

## 7. Dynamic Recommendations Matching Engine

### 7.1 Get Personalized Matches
Dynamically cross-references the buyer's saved preferences (city, budget preset, property types) against active database listings and computes a match score percentage badge.

```http
GET /api/buyer/recommendations/
Authorization: Bearer <token>
```

#### Response (`200 OK`)
```json
{
  "preferences": {
    "city": "Bhubaneswar",
    "types": ["Buy", "Commercial"],
    "budget": "1cr",
    "localities": "Patia, Khandagiri"
  },
  "total_count": 8,
  "results": [
    {
      "id": "LST1209260001",
      "listing_id": "LST1209260001",
      "title": "3 BHK Luxury Flat in Patia",
      "price": "₹85.00 Lakh",
      "location": "Patia, Bhubaneswar",
      "image": "/media/properties/images/patia.jpg",
      "type": "Apartment",
      "bhk": "3 BHK",
      "match": 98,
      "matchScore": "98% Match"
    }
  ]
}
```

---

## 8. Complementary Buyer Role Endpoints

In addition to `/api/buyer/`, the Buyer role connects with these core APIs:

| Feature Area | Endpoint | Method | Description |
|---|---|---|---|
| **Wishlist** | `/api/wishlist/` | `GET` | Retrieve saved wishlist properties. |
| **Wishlist Toggle** | `/api/wishlist/toggle/<listing_id>/` | `POST` | 1-Click add or remove property from wishlist. |
| **Submitted Enquiries** | `/api/enquiry/enquiries/` | `GET` | Automatically returns enquiries submitted by the logged-in buyer. |
| **Contact Reveals** | `/api/enquiry/reveal-contact/<listing_id>/` | `POST` | Unlocks owner contact details. Free & unlimited by default; enforces quota in Plan Enforcement Mode. |
| **Reveal Credits** | `/api/enquiry/credits/my/` | `GET` | Returns buyer credit balance (`credits_total`, `credits_used`, `credits_remaining`, `is_unlimited`, `is_plan_enforced`). |
| **Buyer Plans** | `/api/subscriptions/plans/?role=BUYER` | `GET` | Returns active Buyer plans if configured by Admin. |
| **Active Plan** | `/api/subscriptions/my/` | `GET` | Returns user's active subscription status and quota. |
| **Account Profile** | `/api/auth/profile/` | `GET`, `PUT` | View or update personal information. |
| **Change Password** | `/api/auth/change-password/` | `POST` | Update account password. |
| **Logout** | `/api/auth/logout/` | `POST` | Invalidate session, blacklist refresh token, and clear FCM device tokens. |
| **Delete Account** | `/api/auth/delete-account/` | `POST`, `DELETE` | Self-service account deactivation with password verification. |
| **Notifications Inbox** | `/api/notifications/` | `GET` | Read all in-app notifications dispatched by buyer signals. |

---

## 9. Automated Lifecycle Signals & Notifications

The `BuyerPortal` includes a dedicated signals and notifications package:

1. **Buyer Welcome (`post_save` on User):**
   * Auto-initializes default `BuyerPreferences`.
   * Sends a welcome notification to the user's `/api/notifications/` inbox.
2. **Requirement Posted (`post_save` on BuyerRequirement):**
   * Confirms requirement posting to the buyer.
   * Broadcasts an alert to all Admin and CityNest Agent accounts.
3. **Saved Search Matching (`post_save` on PropertyListing):**
   * When a property is approved (`moderation_status="APPROVED"`), scans active `BuyerSavedSearch` filters (`city`, `locality`, `noof_bhk`, `max_price`).
   * Delivers an instant match notification to buyers with `action_url="/properties/{listing_id}"`.
4. **Low Credit Warning (`post_save` on ContactRevealCredit):**
   * **Free & Unlimited Mode (Default)**: Automatically suppressed (no false warnings).
   * **Plan Enforcement Mode**: Triggers when remaining credits drop to $\le 1$, prompting the buyer to upgrade their plan for additional owner contact reveals.

---

## 10. Top Property Agents (Buyer Home Page & Agent Directory)

Allows buyers to discover vetted top real estate agents and brokers (`BUILDER_AGENT`) on the homepage, explore an agent's deep profile and live property inventory, and submit direct enquiries.

> [!NOTE]
> * **Agent Role**: Displays independent commercial real estate agents (`BUILDER_AGENT`). In-house internal staff (`CITY_NEST_AGENT`) are excluded.
> * **Field Exclusions**: Per product specifications, `rating`, `reviews_count`, and `rera_number` are strictly excluded from all agent cards, profiles, and responses.

### 10.1 List Top Property Agents (Home Page & Directory)

* **Endpoints:**
  * `GET /api/buyer/top-agents/`
  * `GET /api/top-agents/` (Root alias)
  * `GET /api/buyer/agents/` (All agents directory)
  * `GET /api/agents/` (Root alias)
* **Auth:** Optional (`AllowAny`)
* **Query Parameters:**
  * `is_top_only` (bool, default `true` for `/top-agents/`): Filters for featured top agents. If none marked, returns verified active agents. Set `false` to search all agents.
  * `city` (string): Filter by operating city or address city (e.g. `Bhubaneswar`).
  * `locality` (string): Filter by operating locality (e.g. `Patia`).
  * `search` (string): Search by agent name or agency name.

**Response (`200 OK`):**
```json
{
  "status": "success",
  "count": 1,
  "agents": [
    {
      "id": 14,
      "user_id": "BA2609240001",
      "name": "Subhashree Mahapatra",
      "agency_name": "Kalinga Prime Realty",
      "profile_image": "http://127.0.0.1:8000/media/profile_images/builder_agent/BA2609240001/subhashree.jpg",
      "city": "Bhubaneswar",
      "operating_localities": [
        "Patia",
        "Jaydev Vihar",
        "Khandagiri"
      ],
      "experience_years": 8,
      "active_listings_count": 12,
      "is_verified": true,
      "phone": "9876543210",
      "mobile_number": "9876543210",
      "email": "subhashree@kalingaprime.in",
      "badges": [
        "Verified Agent",
        "Top Agent"
      ],
      "about": "Specialized in luxury residential properties and smart villas across Bhubaneswar."
    }
  ]
}
```

---

### 10.2 Agent Deep Profile & Live Inventory

* **Endpoints:**
  * `GET /api/buyer/agents/<identifier>/`
  * `GET /api/agents/<identifier>/` (Root alias)
* **Auth:** Optional (`AllowAny`)
* **Identifier:** Agent's `user_id` (e.g. `BA2609240001`), database `id`, or registered email/mobile.

**Response (`200 OK`):**
```json
{
  "id": 14,
  "user_id": "BA2609240001",
  "name": "Subhashree Mahapatra",
  "agency_name": "Kalinga Prime Realty",
  "profile_image": "http://127.0.0.1:8000/media/profile_images/builder_agent/BA2609240001/subhashree.jpg",
  "city": "Bhubaneswar",
  "operating_localities": [
    "Patia",
    "Jaydev Vihar",
    "Khandagiri"
  ],
  "experience_years": 8,
  "active_listings_count": 12,
  "is_verified": true,
  "phone": "9876543210",
  "mobile_number": "9876543210",
  "email": "subhashree@kalingaprime.in",
  "badges": [
    "Verified Agent",
    "Top Agent"
  ],
  "about": "Specialized in luxury residential properties and smart villas across Bhubaneswar.",
  "full_address": "Suite 401, DLF Cybercity, Patia, Bhubaneswar, Odisha, 751024",
  "license_number": "OR-AGT-2024-889",
  "specialization": [
    "Residential",
    "Commercial",
    "Luxury Villas"
  ],
  "deals_closed": 124,
  "total_listings_count": 12,
  "properties": [
    {
      "id": "LST0101260001",
      "listing_id": "LST0101260001",
      "title": "3 BHK Luxury Villa in Patia",
      "listing_type": "Sale",
      "sale_type": "New",
      "property_type": "Villa",
      "price": "12500000.00",
      "price_unit": "",
      "city": "Bhubaneswar",
      "locality": "Patia",
      "full_address": "Plot 42, Silicon Hills, Patia",
      "bhk": "3",
      "carpet_area": "2400 sq.ft",
      "image": "http://127.0.0.1:8000/media/properties/images/villa1.jpg",
      "is_verified": true,
      "is_featured": true,
      "created_at": "2026-09-30T10:15:00Z"
    }
  ]
}
```

---

### 10.3 Contact Agent (Direct Lead Submission)

* **Endpoints:**
  * `POST /api/buyer/agents/<identifier>/contact/`
  * `POST /api/agents/<identifier>/contact/` (Root alias)
* **Auth:** Optional (`AllowAny` - supports logged-in buyers and anonymous leads)

**Request Payload:**
```json
{
  "name": "Amit Sharma",
  "phone": "9988776655",
  "email": "amit.buyer@example.com",
  "message": "I would like to arrange a site visit for the 3 BHK Luxury Villa in Patia.",
  "property_id": "LST0101260001",
  "contact_type": "message"
}
```

**Response (`201 Created`):**
```json
{
  "status": "success",
  "message": "Your contact request has been sent to the agent successfully.",
  "enquiry_id": 295
}
```

---

### 10.4 Admin Toggle Top Agent & Badge

* **Endpoint:** `PATCH /api/buyer/agents/<identifier>/toggle-top/`
* **Auth:** Required (`IsAuthenticated` with `is_staff=True` or `role="ADMIN"`)

**Request Payload:**
```json
{
  "is_top_agent": true,
  "display_order": 1,
  "is_verified": true
}
```

**Response (`200 OK`):**
```json
{
  "status": "success",
  "agent_id": "BA2609240001",
  "is_top_agent": true,
  "is_verified": true,
  "display_order": 1,
  "sort_order": 1
}
```

---

## 11. India's Top Real Estate Builders (Buyer Home Page & Developer Directory)

Allows buyers to discover vetted top property developers and construction groups across India, explore deep developer profiles with verified track records, browse live project portfolios categorized by development status, and submit direct sales inquiries.

> [!NOTE]
> Per product specifications, `rating`, `reviews_count`, and `rera_number` are strictly excluded from all developer cards, profiles, project snippets, and responses.

### 11.1 List Top Real Estate Builders (Home Page & Directory)

* **Endpoints:**
  * `GET /api/buyer/top-builders/`
  * `GET /api/top-builders/` (Root alias)
  * `GET /api/builders/top/` (Root alias)
  * `GET /api/buyer/builders/` (All developers directory)
  * `GET /api/builders/` (Root alias)
* **Auth:** Optional (`AllowAny`)
* **Query Parameters:**
  * `is_top_only` (bool, default `true` for `/top-builders/`): Filters for featured top builders. If none marked, returns verified active builders. Set `false` to search all builders.
  * `city` (string): Filter by operating city or HQ city (e.g. `Bhubaneswar`, `Cuttack`).
  * `search` (string): Search by company name or developer team name.

**Response (`200 OK`):**
```json
{
  "status": "success",
  "count": 1,
  "builders": [
    {
      "id": 8,
      "user_id": "BL2609240001",
      "company_name": "Utkal Prime Developers",
      "logo": "http://127.0.0.1:8000/media/builder/logos/utkal_logo.png",
      "cover_image": "http://127.0.0.1:8000/media/builder/covers/utkal_banner.jpg",
      "experience_years": 24,
      "established_year": 2000,
      "city": "Bhubaneswar",
      "state": "Odisha",
      "operating_cities": [
        "Bhubaneswar",
        "Cuttack",
        "Puri"
      ],
      "total_projects": 20,
      "ongoing_projects": 5,
      "completed_projects": 15,
      "starting_price": "₹65.0 Lakh",
      "is_verified": true,
      "badges": [
        "Verified Developer",
        "Top Builder"
      ],
      "about": "Pioneering premium residential townships, commercial complexes, and luxury high-rises across Odisha."
    }
  ]
}
```

---

### 11.2 Developer Deep Profile & Live Project Portfolio

* **Endpoints:**
  * `GET /api/buyer/builders/<identifier>/`
  * `GET /api/builders/<identifier>/` (Root alias)
* **Auth:** Optional (`AllowAny`)
* **Identifier:** Developer's `user_id` (e.g. `BL2609240001`), database `id`, or `company_name`.

**Response (`200 OK`):**
```json
{
  "id": 8,
  "user_id": "BL2609240001",
  "company_name": "Utkal Prime Developers",
  "logo": "http://127.0.0.1:8000/media/builder/logos/utkal_logo.png",
  "cover_image": "http://127.0.0.1:8000/media/builder/covers/utkal_banner.jpg",
  "experience_years": 24,
  "established_year": 2000,
  "city": "Bhubaneswar",
  "state": "Odisha",
  "operating_cities": [
    "Bhubaneswar",
    "Cuttack",
    "Puri"
  ],
  "total_projects": 20,
  "ongoing_projects": 5,
  "completed_projects": 15,
  "starting_price": "₹65.0 Lakh",
  "is_verified": true,
  "badges": [
    "Verified Developer",
    "Top Builder"
  ],
  "about": "Pioneering premium residential townships, commercial complexes, and luxury high-rises across Odisha.",
  "address": "Utkal Signature, Pahala, NH-16, Bhubaneswar",
  "website": "https://utkalbuilders.example.com",
  "contact_person": "Sharad Patnaik",
  "contact_email": "sales@utkalbuilders.example.com",
  "contact_mobile": "9222333444",
  "projects_summary": {
    "all": 6,
    "ongoing": 3,
    "upcoming": 1,
    "ready_to_move": 1,
    "completed": 1
  },
  "projects": [
    {
      "id": "PRJ0101260001",
      "project_id": "PRJ0101260001",
      "title": "Utkal Royal Heights",
      "project_name": "Utkal Royal Heights",
      "slug": "utkal-royal-heights-bhubaneswar-prj0101260001",
      "project_type": "Residential",
      "project_status": "Under Construction",
      "price": "6500000.00",
      "min_price": "6500000.00",
      "max_price": "14500000.00",
      "price_display": "₹65.0 Lakh - ₹1.45 Cr",
      "city": "Bhubaneswar",
      "locality": "Pahala",
      "full_address": "Pahala Square, Bhubaneswar-Cuttack Expressway",
      "total_land_area": "6.2 Acres",
      "total_units": 320,
      "available_units": 85,
      "launch_date": "2024-03-15",
      "expected_possession_date": "2027-12-31",
      "cover_image": "http://127.0.0.1:8000/media/projects/covers/royal_heights.jpg",
      "is_featured": true,
      "created_at": "2026-09-20T11:00:00Z"
    }
  ]
}
```

---

### 11.3 Contact Developer (Direct Inquiry / Callback Request)

* **Endpoints:**
  * `POST /api/buyer/builders/<identifier>/contact/`
  * `POST /api/builders/<identifier>/contact/` (Root alias)
* **Auth:** Optional (`AllowAny` - supports logged-in buyers and anonymous leads)

**Request Payload:**
```json
{
  "name": "Priyanka Mishra",
  "phone": "9887766554",
  "email": "priyanka.buyer@example.com",
  "preferred_bhk": "3 BHK",
  "budget": 8500000.00,
  "message": "Interested in Utkal Royal Heights floor plans, payment schedule, and brochure.",
  "project_id": "PRJ0101260001",
  "contact_type": "whatsapp"
}
```

**Response (`201 Created`):**
```json
{
  "status": "success",
  "message": "Your enquiry has been submitted to the developer successfully.",
  "lead_id": 17
}
```

---

### 11.4 Admin Toggle Top Developer & Badge

* **Endpoints:**
  * `PATCH /api/admin/builders/<identifier>/toggle-top/`
  * `PATCH /api/buyer/builders/<identifier>/toggle-top/`
  * `PATCH /api/builders/<identifier>/toggle-top/`
* **Auth:** Required (`IsAuthenticated` with `is_staff=True` or `role="ADMIN"`)

**Request Payload:**
```json
{
  "is_top_builder": true,
  "display_order": 1,
  "is_verified": true
}
```

**Response (`200 OK`):**
```json
{
  "status": "success",
  "builder_id": "BL2609240001",
  "company_name": "Utkal Prime Developers",
  "is_top_builder": true,
  "is_verified": true,
  "display_order": 1
}
```
