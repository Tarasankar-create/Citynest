# CityNest Field Agent Portal & Operations API Documentation

The **AgentPortal** module serves internal CityNest Field Agents (`role="CITY_NEST_AGENT"`) and Platform Admins. It equips field agents with a unified operational dashboard, a lead CRM workspace, duty shift & availability scheduling, a dual-stream commission ledger, and physical property inspection workflows.

---

## Base URLs
- Primary: `/api/agent-portal/`
- Backward-compatible alias: `/api/agent/`

---

## Authentication & Role Permissions
- All endpoints require `Authorization: Bearer <token>`.
- Permitted Roles: `CITY_NEST_AGENT` and `ADMIN`.
- Third-party builder agents (`BUILDER_AGENT`) or standard buyers receive `403 Forbidden`.

---

## 1. Unified Agent Dashboard

**GET** `/api/agent-portal/dashboard/`

Centralized operational dashboard providing aggregated KPIs, today's action schedule, and recent activity streams.

### Response — 200 OK
```json
{
  "agent": {
    "user_id": "CNA991001",
    "name": "Ramesh Field Agent",
    "role": "CITY_NEST_AGENT",
    "city": "Bhubaneswar"
  },
  "kpis": {
    "inspections": {
      "total": 12,
      "pending": 3,
      "in_progress": 2,
      "verified": 7
    },
    "leads": {
      "total": 24,
      "new": 5,
      "read": 3,
      "contacted": 14,
      "closed": 2,
      "follow_ups_today": 4,
      "follow_ups_overdue": 1
    },
    "callbacks": {
      "assigned": 6,
      "unclaimed_pool": 2
    },
    "commission": {
      "total_deals_closed": 8,
      "total_sales_volume": "34500000.00",
      "formatted_sales_volume": "₹3.45 Cr",
      "lifetime_earnings": "345000.00",
      "formatted_lifetime_earnings": "₹3,45,000",
      "month_to_date_earnings": "45000.00",
      "formatted_mtd_earnings": "₹45,000",
      "paid_earnings": "300000.00",
      "formatted_paid_earnings": "₹3,00,000",
      "pending_payout": "45000.00",
      "formatted_pending_payout": "₹45,000"
    }
  },
  "today_schedule": {
    "date": "2026-10-12",
    "inspections_count": 2,
    "inspections": [
      {
        "listing_id": "LST0809260001",
        "title": "3BHK Luxury Apartment",
        "property_type": "Apartment",
        "verification_status": "in_progress",
        "slot_time": "11:30 AM",
        "slot_datetime": "2026-10-12T11:30:00+05:30",
        "full_address": "Plot 102, Patia, Bhubaneswar",
        "city": "Bhubaneswar",
        "thumbnail_image": "https://media.citynest.in/properties/images/thumb1.jpg",
        "checklist_url": "/agent-portal/properties/LST0809260001/start-checklist/"
      }
    ],
    "follow_ups_count": 4,
    "follow_ups": [
      {
        "id": 14,
        "name": "Pooja Lead",
        "mobile": "9876500099",
        "email": "pooja@test.com",
        "listing_id": "LST0809260001",
        "status": "contacted",
        "notes": "Looking for 3BHK south-facing, budget 65L",
        "follow_up_time": "03:00 PM"
      }
    ]
  },
  "recent_activity": {
    "latest_leads": [],
    "latest_inspections": [],
    "latest_deals": []
  }
}
```

---

## 2. My Enquiry / Leads CRM

**GET** `/api/agent-portal/my-enquiries/`

Dedicated lead management CRM for CityNest Field Agents.

### Query Parameters
- `?filter=all` *(default)*: All assigned buyer inquiries.
- `?filter=new`: Fresh, unread inquiries.
- `?filter=today_follow_ups`: Leads scheduled for follow-up today or overdue.
- `?filter=contacted`: Leads in conversation.
- `?filter=closed`: Resolved/closed leads.
- `?filter=callbacks`: Instant callback requests (assigned + unclaimed pool).
- `?search=<keyword>`: Searches name, mobile, email, property ID, and notes.

### Response — 200 OK
```json
{
  "tab_counts": {
    "all": 24,
    "new": 5,
    "today_follow_ups": 4,
    "contacted": 14,
    "closed": 2,
    "callbacks": 8
  },
  "filter": "all",
  "total_items": 24,
  "enquiries": [
    {
      "id": 14,
      "name": "Pooja Lead",
      "mobile": "9876500099",
      "email": "pooja@test.com",
      "message": "Interested in 3BHK",
      "enquiry_type": "VISIT",
      "status": "contacted",
      "buyer_status_label": "Contacted",
      "property": {
        "listing_id": "LST0809260001",
        "title": "3BHK Luxury Apartment",
        "property_type": "Apartment",
        "city": "Bhubaneswar",
        "price": "4500000.00",
        "thumbnail_image": "https://media.citynest.in/properties/images/thumb1.jpg",
        "is_project": false
      },
      "follow_up_date": "2026-10-12T15:00:00+05:30",
      "follow_up_time_formatted": "12 Oct, 03:00 PM",
      "is_follow_up_due": true,
      "notes": "Looking for 3BHK south-facing",
      "created_at": "2026-10-10T10:00:00+05:30",
      "relative_time": "2d ago"
    }
  ],
  "callbacks": []
}
```

---

## 3. Claim Instant Callback

**POST** `/api/agent-portal/callbacks/{id}/claim/`

Claims an unassigned callback from the public pool.

### Response — 200 OK
```json
{
  "message": "Callback successfully claimed.",
  "callback_id": 5,
  "assigned_agent": "Ramesh Field Agent",
  "status": "pending"
}
```

---

## 4. My Commission & Payouts Hub

**GET** `/api/agent-portal/my-commission/`

Agent's financial earnings, dual-stream breakdown, saved bank profile, and deals/payouts ledger.

### Response — 200 OK
```json
{
  "agent": {
    "user_id": "CNA991001",
    "name": "Ramesh Field Agent",
    "role": "CITY_NEST_AGENT"
  },
  "summary": {
    "total_deals_closed": 8,
    "total_sales_volume": "34500000.00",
    "formatted_sales_volume": "₹3.45 Cr",
    "lifetime_earnings": "345000.00",
    "formatted_lifetime_earnings": "₹3,45,000",
    "month_to_date_earnings": "45000.00",
    "formatted_mtd_earnings": "₹45,000",
    "paid_earnings": "300000.00",
    "formatted_paid_earnings": "₹3,00,000",
    "pending_payout": "45000.00",
    "formatted_pending_payout": "₹45,000"
  },
  "streams_breakdown": {
    "deal_brokerage": {
      "label": "Property Deal Commission",
      "deals_count": 5,
      "volume": "34500000.00",
      "formatted_volume": "₹3.45 Cr",
      "earnings": "340000.00",
      "formatted_earnings": "₹3,40,000"
    },
    "verified_inspections": {
      "label": "Verified Tag Inspections",
      "inspections_deals_count": 3,
      "verified_properties_total": 7,
      "earnings": "5000.00",
      "formatted_earnings": "₹5,000"
    }
  },
  "banking_profile": {
    "has_profile": true,
    "beneficiary_name": "Ramesh Field Agent",
    "bank_name": "HDFC Bank",
    "bank_account_masked": "**** **** 7890",
    "bank_ifsc": "HDFC0001234",
    "upi_id": "ramesh@okhdfcbank",
    "pan_number_masked": "ABCDE****F",
    "is_verified": true,
    "profile_url": "/api/commission/agent/banking-profile/"
  },
  "deals": [
    {
      "deal_id": "COM1210260001",
      "category": "Residential Sale",
      "property_title": "Ramesh Assigned Flat",
      "city": "Bhubaneswar",
      "client_name": "Pooja Lead",
      "deal_value": "4500000.00",
      "formatted_deal_value": "₹45.00 L",
      "commission_rate": 2.0,
      "agent_payout": "45000.00",
      "formatted_agent_payout": "₹45,000",
      "status": "approved",
      "deal_date": "2026-10-12",
      "invoice_number": "INV-COM1210260001",
      "invoice_url": "/api/commission/deals/COM1210260001/invoice/"
    }
  ],
  "payouts": []
}
```

---

## 5. Physical Property Verification Workflow

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/agent-portal/properties/` | Lists physical properties assigned to the logged-in agent for on-site inspection. |
| `GET` | `/api/agent-portal/properties/{listing_id}/` | Full inspection brief: owner contact, coordinates, scheduled slot time, and checklist status. |
| `POST` | `/api/agent-portal/properties/{listing_id}/start-checklist/` | Initializes or resumes the on-site verification checklist (`status="in_progress"`). Syncs `InspectionSlot.status="in_progress"` and notifies owner. |
| `POST` | `/api/agent-portal/properties/{listing_id}/checklist/save/` | Saves ownership documents, owner ID proof, notes, and uploads physical site inspection photos. |
| `POST` | `/api/agent-portal/properties/{listing_id}/send-otp/` | Triggers a 6-digit OTP to the property owner's registered mobile number to confirm physical inspection. |
| `POST` | `/api/agent-portal/properties/{listing_id}/verify-otp/` | Submits the owner's OTP to officially complete inspection and grant the **Verified Tag** (`verification_status="verified"`). Marks active `InspectionSlot.status="completed"` and resets approval validity clock. |
| `POST` | `/api/agent-portal/properties/{listing_id}/missed-visit/` | Records missed visit when owner/property is unavailable. Preserves verified badge request and fee, prompts owner to reschedule. |
| `POST` | `/api/agent-portal/properties/{listing_id}/reject-verification/` | Officially rejects/fails on-site verification with recorded reason; cancels slot, alerts owner and admin team. |

### 5.1 Record Missed Visit / Owner Absent
**`POST`** `/api/agent-portal/properties/{listing_id}/missed-visit/`  
*(Alias: `/api/agent/properties/{listing_id}/missed-visit/`)*

* **Access**: Assigned Field Agent or Platform Admin.
* **Purpose**: Used when the field agent visits the property but the owner is temporarily unavailable, gates/doors are locked, or the caretaker is absent.
* **Behavior**:
  * Requires mandatory `"reason"` (or `"remarks"`).
  * Cancels the active inspection slot with the missed visit reason.
  * Resets `slot_booking_datetime = None` and `assigned_agent = None` so a fresh slot can be booked.
  * **Critically Preserves Verified Tag Request**: Keeps `request_verified_tag = True` and `verification_fee_paid = True`, resetting `verification_status = "pending"`.
  * Dispatches an in-app notification to the owner reassuring them that their badge request is safe and providing a direct link to reschedule.
* **Request Body**:
```json
{
  "reason": "Owner was traveling and caretaker had no access key to the property."
}
```
* **Response — 200 OK**:
```json
{
  "success": true,
  "message": "Missed visit recorded successfully. Owner notified to reschedule slot.",
  "listing_id": "LST2407260001",
  "verification_status": "pending",
  "request_verified_tag": true,
  "verification_fee_paid": true
}
```

### 5.2 Reject / Fail Physical Verification
**`POST`** `/api/agent-portal/properties/{listing_id}/reject-verification/`  
*(Alias: `/api/agent/properties/{listing_id}/reject-verification/`)*

* **Access**: Assigned Field Agent or Platform Admin.
* **Purpose**: Used when physical inspection reveals that the property does not exist, boundaries/documents are disputed, or the owner refuses on-site verification.
* **Behavior**:
  - Requires mandatory `"reason"`.
  - Cancels assigned inspection slots and triggers cancellation signals.
  - Logs rejection remarks on `PropertyVerificationChecklist`.
  - Resets `listing.verification_status = "unverified"`, `request_verified_tag = False`, and stores `rejection_reason`.
  - Dispatches In-App notifications and Push alerts to both the property owner and admin team.
  - Transitions owner to standard listing plan selection so they can proceed without the verified badge.

#### Request Body:
```json
{
  "reason": "Site boundaries are currently in dispute with neighboring property and landmarks do not match uploaded documentation."
}
```

#### Response — 200 OK:
```json
{
  "success": true,
  "message": "Physical verification rejected and recorded successfully.",
  "listing_id": "LST2407260001",
  "verification_status": "unverified",
  "rejection_reason": "Site boundaries are currently in dispute with neighboring property and landmarks do not match uploaded documentation."
}
```

### 5.3 Moderation Status & Integrity Guards
1. **Moderation Status Guard**: `start-checklist`, `send-otp`, and `verify-otp` strictly require `listing.moderation_status == "approved"`. If a listing is rejected or under revision, requests are rejected with `400 Bad Request`.
2. **Inspection Slot Lifecycle Sync**:
   * Starting the checklist (`start-checklist`) transitions active `InspectionSlot.status` to `in_progress`.
   * Successful OTP confirmation (`verify-otp`) transitions active `InspectionSlot.status` to `completed`.
3. **Quota Expiration Protection**: Upon OTP verification, if the owner's active subscription quota expired while waiting for the physical inspection visit, the listing is not auto-activated; instead, the owner is routed to Page 2 (`/payment-page`) to pay for their listing plan.

---

## 6. Field Agent Availability & Shift Scheduling

Field agent availability directly controls **on-site physical property inspection slot bookings** for the "Verified Tag" (`PropertyListing.assigned_agent`). When property owners pay for verification and select a time slot on the platform, `AvailabilityConfig.slot_engine` checks which field agents in the property's city are marked `present` during those hours (`start_time` to `end_time`).

### 6.1 View Shift Schedule & Upcoming Roster
**GET** `/api/agent-portal/availability/?days=14`

#### Query Parameters
- `?days=14` *(optional, 1–30, default: 14)*: Number of forward calendar days to inspect.

#### Response — 200 OK
```json
{
  "agent": {
    "user_id": "CNA991001",
    "name": "Ramesh Field Agent",
    "role": "CITY_NEST_AGENT"
  },
  "city_assignment": {
    "assigned_city": "Bhubaneswar",
    "city_assigned_date": "2026-01-15T09:00:00+05:30"
  },
  "today": {
    "date": "2026-10-12",
    "day_name": "Monday",
    "status": "present",
    "status_label": "Present",
    "shift": "09:00 AM - 06:00 PM",
    "start_time": "09:00",
    "end_time": "18:00",
    "remarks": "On field duty"
  },
  "upcoming_roster": [
    {
      "date": "2026-10-12",
      "day_name": "Monday",
      "is_today": true,
      "status": "present",
      "status_label": "Present",
      "shift": "09:00 AM - 06:00 PM",
      "start_time": "09:00",
      "end_time": "18:00",
      "remarks": "",
      "scheduled_inspections_count": 2,
      "scheduled_inspections": []
    },
    {
      "date": "2026-10-13",
      "day_name": "Tuesday",
      "is_today": false,
      "status": null,
      "status_label": "Not Set",
      "shift": "Not Set",
      "start_time": null,
      "end_time": null,
      "remarks": "",
      "scheduled_inspections_count": 0,
      "scheduled_inspections": []
    }
  ]
}
```

---

### 6.2 Set Shift Hours, Weekly Schedule & Leave
**POST** `/api/agent-portal/availability/`

Supports three actions via `"action"` parameter:

#### Option A: Set Recurring Weekly Working Days & Hours (`action="weekly_schedule"`)
Generates/updates records for the next $N$ weeks (e.g. 4 weeks = 28 days) according to selected working days and shift hours. Preserves existing approved personal leaves by default:
```json
{
  "action": "weekly_schedule",
  "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
  "start_time": "09:00:00",
  "end_time": "18:00:00",
  "weeks_ahead": 4,
  "preserve_leaves": true
}
```

Response:
```json
{
  "message": "Weekly schedule successfully applied for 4 weeks ahead.",
  "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
  "shift_hours": "09:00 AM - 06:00 PM",
  "records_created": 24,
  "records_updated": 4,
  "preserved_leaves_count": 1,
  "impact_summary": null,
  "warning": null
}
```

#### Option B: Quick-Toggle Today's Duty Status (`action="today_status"`)
Allows the field agent to mark themselves on duty or emergency leave immediately. If marking leave with existing bookings today, the system automatically triggers cascade reassignment to available colleagues in the city:
```json
{
  "action": "today_status",
  "status": "on_leave",
  "remarks": "Fever & unwell"
}
```
*(Status options: `present`, `half_day`, `on_leave`, `absent`)*

Response (with automated reassignment):
```json
{
  "message": "Today's availability status updated to On Leave.",
  "date": "2026-10-12",
  "status": "on_leave",
  "shift": "On Leave",
  "impact_summary": {
    "affected_inspections_count": 2,
    "reassigned_count": 2,
    "unassigned_alerts_count": 0
  },
  "warning": null
}
```

#### Option C: Specific Date Override or Leave (`action="date_override"`)
Allows taking a specific future date off or setting custom hours for an inspection day:
```json
{
  "action": "date_override",
  "date": "2026-10-18",
  "status": "on_leave",
  "remarks": "Family emergency leave"
}
```

Response:
```json
{
  "message": "Availability for 2026-10-18 set to On Leave.",
  "date": "2026-10-18",
  "status": "on_leave",
  "remarks": "Family emergency leave",
  "impact_summary": {
    "affected_inspections_count": 1,
    "reassigned_count": 1,
    "unassigned_alerts_count": 0
  },
  "warning": null
}
```
