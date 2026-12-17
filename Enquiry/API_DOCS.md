# Enquiry — Leads, Inquiries & Instant Callbacks API

Base URL: `/api/enquiry/`

This app manages customer enquiries, site-visit requests, instant callback requests, and credit-gated direct contact reveals for property listings.

---

## Role-Based Access Summary

| Endpoint | Method | Public (Guest) | Buyer | City Nest Agent | Owner / Builder Agent | Admin |
|---|---|---|---|---|---|---|
| `/enquiries/` | `POST` | ✅ Yes | ✅ Yes (linked to user) | ❌ | ❌ | ❌ |
| `/enquiries/` | `GET` | ❌ 401 | Own enquiries | Assigned enquiries | Enquiries on own properties/projects | All enquiries |
| `/enquiries/{id}/` | `GET` | ❌ 401 | Own enquiry | Assigned enquiry | Property/project enquiry (auto-marks `read`) | All enquiries |
| `/enquiries/{id}/` | `PATCH` | ❌ 401 | ❌ 403 | Assigned enquiry | ✅ Update `status`, `notes` | All enquiries |
| `/enquiries/{id}/` | `DELETE` | ❌ 401 | ❌ 403 | ❌ 403 | ❌ 403 | All enquiries |
| `/properties-summary/` | `GET` | ❌ 401 | ❌ 403 | ❌ 403 | ✅ Property-wise enquiry counters | All properties |
| `/callbacks/` | `POST` | ✅ Yes | ✅ Yes | ✅ Yes | ✅ Yes | ✅ Yes |
| `/callbacks/` | `GET` | ❌ 401 | ❌ 403 | Assigned / unassigned | ❌ 403 | All callbacks |
| `/callbacks/{id}/` | `PATCH` | ❌ 401 | ❌ 403 | Assigned callback | ❌ 403 | All callbacks |
| `/reveal-contact/{listing_id}/` | `POST` | ❌ 401 | ✅ (Unlimited by default / Plan Quota) | ❌ 403 | ❌ 403 | ✅ (Unlimited) |
| `/credits/my/` | `GET` | ❌ 401 | ✅ Own balance & policy | ✅ | ✅ | ✅ |

---

## Data Models

### 1. Enquiry Object
```json
{
  "id": 1,
  "listing_id": "LST0809260001",
  "buyer": 4,
  "buyer_user_id": "B0809260001",
  "name": "Rajesh Kumar",
  "mobile": "9876543210",
  "email": "rajesh@example.com",
  "message": "I am interested in this 3BHK flat. When can I visit?",
  "enquiry_type": "VISIT",
  "status": "NEW",
  "assigned_agent": 2,
  "agent_id": "CNA0809260001",
  "agent_name": "Suresh Agent",
  "follow_up_date": "2026-09-12T10:00:00+05:30",
  "notes": "Interested in morning slot visit.",
  "created_at": "2026-09-08T13:00:00.000000+05:30",
  "updated_at": "2026-09-08T13:05:00.000000+05:30"
}
```

| Field | Type | Description |
|---|---|---|
| `id` | integer | Read-only primary key |
| `listing_id` | string | Optional. Property listing ID (e.g. `LST0809260001`) |
| `buyer` | integer | Read-only FK to Admin user if authenticated |
| `name` | string | Required. Name of enquirer |
| `mobile` | string | Required. 10+ digit mobile number |
| `email` | string | Optional. Email address |
| `message` | string | Required. Enquiry description or requirement |
| `enquiry_type` | string | `GENERAL`, `VISIT`, `CALL`, `PRICE_DETAILS` |
| `status` | string | `NEW`, `CONTACTED`, `IN_PROGRESS`, `CONVERTED`, `CLOSED`, `LOST` |
| `assigned_agent`| integer | FK to Admin (`role="CITY_NEST_AGENT"`) |
| `follow_up_date`| datetime | Scheduled follow up date/time |
| `notes` | string | Internal CRM notes |

---

## 1. Submit Public Enquiry

**POST** `/api/enquiry/enquiries/`  
*Alias Route:* **POST** `/api/leads/enquiries/`

Allows any visitor (or logged-in buyer) to submit an enquiry on a property or project.

> [!IMPORTANT]
> **Active & Moderation Gatekeeping**:
> Enquiries are accepted only on listings/projects that are **active** (`is_active: true`) and **approved** (`moderation_status: "approved"`), and not marked as `sold` or `rented`. Inquiries on unapproved or inactive listings return `400 Bad Request`. Platform Admins and the listing owner/builder bypass this gate.
> 
> **Anti-Spam & 24h Cooldown**:
> If the same buyer (or phone number) submits an inquiry for the same property within a 24-hour window, the API returns `200 OK` with `"is_duplicate": true` and the existing record, avoiding duplicate rows and spam notifications.
> 
> **Guest Auto-Linking**:
> If a guest buyer submits an enquiry using a phone number or email belonging to an existing account, it is automatically linked. Unlinked guest enquiries also link retroactively when the buyer registers or logs in.

### Request Headers
```http
Content-Type: application/json
```
*(Optional: `Authorization: Bearer <token>` if logged in)*

### Request Body
```json
{
  "listing_id": "LST0809260001",
  "name": "Amit Sharma",
  "mobile": "9876543210",
  "email": "amit@example.com",
  "message": "Is price negotiable?",
  "enquiry_type": "PRICE_DETAILS"
}
```

### Response — 201 Created
```json
{
  "message": "Enquiry submitted successfully. Our team or property owner will reach out shortly.",
  "data": {
    "id": 5,
    "listing_id": "LST0809260001",
    "buyer": null,
    "buyer_user_id": null,
    "name": "Amit Sharma",
    "mobile": "9876543210",
    "email": "amit@example.com",
    "message": "Is price negotiable?",
    "enquiry_type": "PRICE_DETAILS",
    "status": "NEW",
    "assigned_agent": null,
    "agent_id": null,
    "agent_name": null,
    "follow_up_date": null,
    "notes": null,
    "created_at": "2026-09-08T13:00:00+05:30",
    "updated_at": "2026-09-08T13:00:00+05:30"
  }
}
```

---

## 2. List Enquiries (Role-Filtered)

**GET** `/api/enquiry/enquiries/`

### Request Headers
```http
Authorization: Bearer <access_token>
```

### Query Parameters (Optional)
- `?status=NEW`
- `?enquiry_type=VISIT`
- `?listing_id=LST0809260001`

### Response — 200 OK
```json
[
  {
    "id": 5,
    "listing_id": "LST0809260001",
    "buyer": 4,
    "buyer_user_id": "B0809260001",
    "name": "Amit Sharma",
    "mobile": "9876543210",
    "email": "amit@example.com",
    "message": "Is price negotiable?",
    "enquiry_type": "PRICE_DETAILS",
    "status": "NEW",
    "assigned_agent": 2,
    "agent_id": "CNA0809260001",
    "agent_name": "Suresh Agent",
    "follow_up_date": null,
    "notes": null,
    "created_at": "2026-09-08T13:00:00+05:30",
    "updated_at": "2026-09-08T13:00:00+05:30"
  }
]
```

---

## 3. Get Single Enquiry Details

**GET** `/api/enquiry/enquiries/{id}/`

### Request Headers
```http
Authorization: Bearer <access_token>
```

### Response — 200 OK
```json
{
  "id": 5,
  "listing_id": "LST0809260001",
  "name": "Amit Sharma",
  "mobile": "9876543210",
  "email": "amit@example.com",
  "message": "Is price negotiable?",
  "enquiry_type": "PRICE_DETAILS",
  "status": "NEW",
  "assigned_agent": 2,
  "agent_name": "Suresh Agent",
  "notes": null,
  "created_at": "2026-09-08T13:00:00+05:30"
}
```

---

## 4. Update Enquiry (Status / Agent / Notes)

**PATCH** `/api/enquiry/enquiries/{id}/`

Allows Admin or assigned Agent to update the pipeline status, internal notes, or follow-up date.

### Request Body
```json
{
  "status": "IN_PROGRESS",
  "follow_up_date": "2026-09-12T16:00:00+05:30",
  "notes": "Discussed floor plan with buyer. Site visit on Saturday.",
  "assigned_agent": 2
}
```

### Response — 200 OK
```json
{
  "id": 5,
  "listing_id": "LST0809260001",
  "status": "contacted",
  "buyer_status_label": "Contacted by Owner",
  "notes": "Called buyer on mobile; discussed pricing and property layout.",
  "whatsapp_url": "https://wa.me/919876543210?text=Hello%20Amit%2C%20thank%20you%20for%20inquiring%20on%20CityNest%20regarding%20LST0809260001."
}
```

> [!NOTE]
> **Status Lifecycle & Buyer Notification:**
> - When an Owner or Builder-Agent updates an enquiry status to `"contacted"` or `"closed"`, an instant in-app and FCM push notification is dispatched to the Buyer.
> - The buyer views the status as `"Contacted by Owner"` or `"Closed"` with zero confusing internal jargon.
> - **Buyer Self-Service**: The prospective buyer can also cancel/close their own inquiry at any time by sending `{"status": "closed", "notes": "<optional reason>"}`. Buyers cannot change assigned agents or set other intermediate statuses.

---

## 4.1. Property-Wise Enquiries Summary

**GET** `/api/enquiry/properties-summary/`
**Access:** Authenticated Owner, Builder Agent, Builder, or Admin

Returns all properties and projects belonging to the logged-in user with aggregated enquiry metrics:

### Query Parameters (Optional)
- `?with_enquiries_only=true`: Only return properties that have at least 1 enquiry.

### Response — 200 OK
```json
{
  "total_managed_items": 2,
  "total_enquiries": 15,
  "new_enquiries": 4,
  "contacted_enquiries": 8,
  "properties": [
    {
      "listing_id": "LST0809260001",
      "is_project": false,
      "title": "3 BHK Luxury Flat in Patia",
      "property_type": "Apartment",
      "city": "Bhubaneswar",
      "price": "7500000.00",
      "thumbnail_image": "https://citynest.com/media/listings/img1.jpg",
      "total_enquiries": 10,
      "new_enquiries": 3,
      "read_enquiries": 1,
      "contacted_enquiries": 5,
      "closed_enquiries": 1,
      "last_enquiry_date": "2026-10-10T12:00:00Z"
    },
    {
      "listing_id": "PRJ0809260001",
      "project_id": "PRJ0809260001",
      "is_project": true,
      "title": "Royal Palm Residency",
      "property_type": "Residential Project",
      "city": "Bhubaneswar",
      "price": "5500000.00",
      "thumbnail_image": "https://citynest.com/media/projects/proj1.jpg",
      "total_enquiries": 5,
      "new_enquiries": 1,
      "read_enquiries": 1,
      "contacted_enquiries": 3,
      "closed_enquiries": 0,
      "last_enquiry_date": "2026-10-09T18:30:00Z"
    }
  ]
}
```

---

## 5. Submit Instant Callback Request

**POST** `/api/enquiry/callbacks/`

Public form for visitors requesting a quick phone callback from CityNest team.

### Request Body
```json
{
  "name": "Priya Verma",
  "mobile": "9812345678",
  "preferred_time": "Morning (9AM-12PM)"
}
```

### Response — 201 Created
```json
{
  "message": "Callback request registered. An agent will call you back shortly.",
  "data": {
    "id": 1,
    "name": "Priya Verma",
    "mobile": "9812345678",
    "preferred_time": "Morning (9AM-12PM)",
    "status": "PENDING",
    "assigned_agent": null,
    "notes": null,
    "created_at": "2026-09-08T13:00:00+05:30"
  }
}
```

---

## 6. List Callbacks (Admin / Agent)

**GET** `/api/enquiry/callbacks/`

### Query Parameters (Optional)
- `?status=PENDING`

### Response — 200 OK
```json
[
  {
    "id": 1,
    "name": "Priya Verma",
    "mobile": "9812345678",
    "preferred_time": "Morning (9AM-12PM)",
    "status": "PENDING",
    "assigned_agent": null,
    "agent_name": null,
    "notes": null,
    "created_at": "2026-09-08T13:00:00+05:30"
  }
]
```

---

## 7. Update Callback Status

**PATCH** `/api/enquiry/callbacks/{id}/`

### Request Body
```json
{
  "status": "CALLED",
  "notes": "Called user and connected with sales agent."
}
```

### Response — 200 OK
```json
{
  "id": 1,
  "name": "Priya Verma",
  "mobile": "9812345678",
  "status": "CALLED",
  "notes": "Called user and connected with sales agent."
}
```

---

## 8. Reveal Owner / Developer Contact (Dynamic Policy Gated)

**POST** `/api/enquiry/reveal-contact/{listing_id}/`  
*Alias Route:* **POST** `/api/leads/reveal-contact/{listing_id}/`

Unlocks direct owner or developer contact details (phone, email, WhatsApp link, and call link).

> [!IMPORTANT]
> **Security & Privacy Gatekeeping**:
> 1. **Active & Moderation Status**: Contact details can only be revealed for listings and projects that are **active** (`is_active: true`) and **approved** (`moderation_status: "approved"`). Calling this endpoint on pending, draft, or rejected listings returns `400 Bad Request` with:
>    ```json
>    {"detail": "Contact details are not available as this property is pending approval or inactive."}
>    ```
> 2. **Availability Status**: Properties marked as `sold` or `rented` return `400 Bad Request` (`"This property has been marked as sold/rented. Contact details and inquiries are closed."`).
> 3. **Privileged Access**: Platform Admins and the listing creator / builder can always reveal contacts on their own listings without restrictions.

- **Free & Unlimited Mode (Current Default)**: When no active subscription plan is created for the `BUYER` role by Admin, all contact reveals are **100% Free & Unlimited** (never throws 403; increments `credits_used` for analytics; returns `credits_remaining: "Unlimited"`, `is_unlimited: true`).
- **Plan Enforcement Mode**: If an Admin creates and activates any subscription plan for buyers, contact reveals deduct 1 credit per unlock according to the buyer's active plan quota. Once exhausted, returns 403 Forbidden.
- **Already Unlocked**: Accessing a previously unlocked contact is always free and does not deduct credits in either mode.

### Request Headers
```http
Authorization: Bearer <access_token>
```

### Response — 200 OK (Free & Unlimited Mode)
```json
{
  "listing_id": "LST0809260001",
  "project_id": null,
  "owner_name": "Ramesh Owner",
  "owner_mobile": "9988776655",
  "owner_email": "ramesh@example.com",
  "whatsapp_number": "9988776655",
  "whatsapp_url": "https://wa.me/919988776655?text=Hi%2C%20I%20am%20interested...",
  "call_url": "tel:9988776655",
  "credits_remaining": "Unlimited",
  "creditsRemaining": "Unlimited",
  "is_unlimited": true,
  "isUnlimited": true,
  "already_unlocked": false,
  "alreadyUnlocked": false
}
```

### Response — 403 Forbidden (Plan Enforcement Mode: Out of Credits)
```json
{
  "detail": "No contact reveal credits remaining. Please upgrade your subscription plan to unlock owner contact details.",
  "credits_remaining": 0,
  "creditsRemaining": 0
}
```

---

## 9. Check Buyer Credits Balance

**GET** `/api/enquiry/credits/my/`

### Request Headers
```http
Authorization: Bearer <access_token>
```

### Response — 200 OK (Free & Unlimited Mode)
```json
{
  "credits_total": 999,
  "creditsTotal": 999,
  "credits_used": 1,
  "creditsUsed": 1,
  "credits_remaining": 999,
  "creditsRemaining": 999,
  "credits_remaining_display": "Unlimited",
  "is_unlimited": true,
  "isUnlimited": true,
  "is_plan_enforced": false,
  "plan_name": "Free Plan (Unlimited)",
  "planName": "Free Plan (Unlimited)",
  "updated_at": "2026-09-08T13:05:00+05:30",
  "updatedAt": "2026-09-08T13:05:00+05:30"
}
```
