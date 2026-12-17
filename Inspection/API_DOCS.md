# Inspection — Property Inspection Scheduling & Queue API

Base URL: `/api/inspection/`

All endpoints require a JWT access token in the `Authorization` header:

```http
Authorization: Bearer <access_token>
```

This app manages on-site physical property inspection bookings, agent assignment, admin inspection queue, and automated 24-hour & 1-hour inspection reminders via Celery Beat.

---

## Role-Based Access Summary

| Endpoint | Method | Admin | Owner | City Nest Agent | Buyer (Customer) |
|---|---|---|---|---|---|
| `/slots/` | `GET` | All slots | Slots for own properties | Slots assigned to agent | ✅ Own booked slots |
| `/slots/` | `POST` | ✅ Yes | ✅ Yes (for own properties) | ✅ Yes | ✅ Yes (Auto-assigns free agent) |
| `/slots/{id}/` | `GET` | All slots | Property slot | Assigned slot | ✅ Own slot |
| `/slots/{id}/` | `PATCH` | ✅ All fields | ❌ 403 | ✅ Status / Remarks (if assigned) | ❌ 403 |
| `/slots/{id}/auto-assign/` | `POST` | ✅ Yes | ✅ Yes (for own properties) | ❌ 403 | ❌ 403 |
| `/slots/{id}/` | `DELETE` | ✅ Yes | ❌ 403 | ❌ 403 | ❌ 403 |
| `/queue/` | `GET` | ✅ Upcoming queue | ❌ 403 | ❌ 403 | ❌ 403 |
| `/agent/{agent_id}/slots/` | `GET` | ✅ Any agent | ❌ 403 | ✅ Own slots only | ❌ 403 |

---

## Data Models

### 1. InspectionSlot Object
```json
{
  "id": 1,
  "listing_id": "LST0809260001",
  "agent": 2,
  "agent_id": "CNA0809260001",
  "agent_name": "Suresh Agent",
  "buyer_name": "John Doe",
  "buyer_mobile": "9876543210",
  "scheduled_datetime": "2026-09-15T10:00:00+05:30",
  "status": "pending",
  "remarks": "Morning visit preferred.",
  "created_at": "2026-09-08T12:00:00+05:30",
  "updated_at": "2026-09-08T12:00:00+05:30"
}
```

| Field | Type | Description |
|---|---|---|
| `id` | integer | Read-only primary key |
| `listing_id` | string | Required. Listing ID (e.g. `LST0809260001`) |
| `agent` | integer | Optional FK to Admin (`role="CITY_NEST_AGENT"`) |
| `agent_id` | string | Read-only agent user_id (e.g. `CNA0809260001`) |
| `agent_name` | string | Read-only agent full name |
| `buyer_name` | string | Required. Name of the prospective buyer/visitor |
| `buyer_mobile` | string | Required. Contact number of the buyer |
| `scheduled_datetime` | datetime | Required. Must be a future datetime. |
| `status` | string | `pending`, `confirmed`, `completed`, `cancelled`, `rescheduled` |
| `remarks` | string | Optional notes or instructions |

---

## 1. List Inspection Slots

**GET** `/api/inspection/slots/`

Returns inspection slots filtered by the caller's role:
- **Admin**: All slots.
- **Agent**: Only slots assigned to this agent.
- **Owner**: Only slots for properties owned by this user.

### Request
```http
GET /api/inspection/slots/
Authorization: Bearer <token>
```

### Response — 200 OK
```json
[
  {
    "id": 1,
    "listing_id": "LST0809260001",
    "agent": 2,
    "agent_id": "CNA0809260001",
    "agent_name": "Suresh Agent",
    "buyer_name": "John Doe",
    "buyer_mobile": "9876543210",
    "scheduled_datetime": "2026-09-15T10:00:00+05:30",
    "status": "pending",
    "remarks": "Morning visit preferred.",
    "created_at": "2026-09-08T12:00:00+05:30",
    "updated_at": "2026-09-08T12:00:00+05:30"
  }
]
```

---

## 2. Book New Inspection Slot (with Auto-Assignment)

**POST** `/api/inspection/slots/`

Available to **Customer (Buyer)**, **Owner**, and **Admin**.

If the `agent` parameter is omitted (or null), the backend automatically runs the intelligent auto-assignment algorithm:
1. **Collision Avoidance**: Excludes any agent with an existing inspection in a ±60 minute window.
2. **Leave Roster Check**: Excludes agents marked `absent` or `on_leave` in `AgentAvailability`.
3. **Dedicated Agent Priority**: Prioritizes the property's assigned agent from `PropertyListing` if free.
4. **City Territory Matching**: Filters agents operating in the listing's city (`AgentCityAssignment`).
5. **Load Balancing**: Selects the agent with the fewest inspections scheduled on that day.

### Request Body (Customer / Buyer Booking)
```json
{
  "listing_id": "LST0809260001",
  "scheduled_datetime": "2026-09-15T10:00:00+05:30",
  "remarks": "Morning visit preferred."
}
```
*(If `buyer_name` and `buyer_mobile` are omitted by an authenticated customer, they are automatically pre-filled from their profile).*

### Response — 201 Created
```json
{
  "id": 1,
  "listing_id": "LST0809260001",
  "agent": 2,
  "agent_id": "CNA0809260001",
  "agent_name": "Suresh Agent",
  "buyer_name": "Rahul Sharma",
  "buyer_mobile": "9876543210",
  "scheduled_datetime": "2026-09-15T10:00:00+05:30",
  "status": "pending",
  "remarks": "Morning visit preferred.",
  "created_at": "2026-09-11T12:00:00+05:30",
  "updated_at": "2026-09-11T12:00:00+05:30"
}
```

---

## 2.1 Auto-Assign / Re-Assign Existing Slot

**POST** `/api/inspection/slots/{id}/auto-assign/`

Manually triggers the auto-assignment engine to select and bind an available free agent to an existing unassigned slot. Available to **Admin** and **Property Owner**.

### Response — 200 OK
```json
{
  "message": "Agent \"Suresh Agent\" (CNA0809260001) auto-assigned successfully.",
  "slot": {
    "id": 1,
    "listing_id": "LST0809260001",
    "agent": 2,
    "agent_id": "CNA0809260001",
    "agent_name": "Suresh Agent",
    "status": "pending"
  }
}
```

---

## 3. Get Single Inspection Slot

**GET** `/api/inspection/slots/{id}/`

### Response — 200 OK
```json
{
  "id": 1,
  "listing_id": "LST0809260001",
  "agent": 2,
  "agent_name": "Suresh Agent",
  "buyer_name": "John Doe",
  "buyer_mobile": "9876543210",
  "scheduled_datetime": "2026-09-15T10:00:00+05:30",
  "status": "pending",
  "remarks": null,
  "created_at": "2026-09-08T12:00:00+05:30"
}
```

---

## 4. Update Inspection Slot (Status / Remarks / Reschedule)

**PATCH** `/api/inspection/slots/{id}/`

Allowed by **Admin** or the **assigned City Nest Agent**.

### Request Body
```json
{
  "status": "confirmed",
  "remarks": "Confirmed with buyer and key collected from owner."
}
```

### Response — 200 OK
```json
{
  "id": 1,
  "listing_id": "LST0809260001",
  "agent": 2,
  "buyer_name": "John Doe",
  "scheduled_datetime": "2026-09-15T10:00:00+05:30",
  "status": "confirmed",
  "remarks": "Confirmed with buyer and key collected from owner."
}
```

---

## 5. Delete Inspection Slot

**DELETE** `/api/inspection/slots/{id}/`

Allowed by **Admin only**.

### Response — 200 OK
```json
{
  "message": "Deleted successfully."
}
```

---

## 6. Admin Inspection Queue

**GET** `/api/inspection/queue/`

Returns all upcoming `pending` and `confirmed` inspection slots chronologically ordered by `scheduled_datetime`. Restricted to **Admin**.

### Response — 200 OK
```json
[
  {
    "id": 1,
    "listing_id": "LST0809260001",
    "agent_name": "Suresh Agent",
    "buyer_name": "John Doe",
    "buyer_mobile": "9876543210",
    "scheduled_datetime": "2026-09-15T10:00:00+05:30",
    "status": "confirmed"
  }
]
```

---

## 7. Agent-Specific Slots View

**GET** `/api/inspection/agent/{agent_id}/slots/`

Returns all inspection slots for a specific agent (e.g. `CNA0809260001`).
- **Admin**: Can query any `agent_id`.
- **Agent**: Can query only their own `agent_id`.

### Response — 200 OK
```json
[
  {
    "id": 1,
    "listing_id": "LST0809260001",
    "agent_id": "CNA0809260001",
    "agent_name": "Suresh Agent",
    "buyer_name": "John Doe",
    "scheduled_datetime": "2026-09-15T10:00:00+05:30",
    "status": "confirmed"
  }
]
```

---

## ⏰ Automated Celery Reminders

Configured in `CELERY_BEAT_SCHEDULE`:
- Runs **every 5 minutes** (`Inspection.tasks.send_inspection_reminders`).
- Automatically scans upcoming slots:
  - **24-hour reminder** (23 to 25 hours ahead)
  - **1-hour reminder** (55 to 65 minutes ahead)
- Dispatches FCM Push & Webhooks to the assigned agent, buyer, and property owner.
- Prevents duplicate alerts by logging to `InspectionReminder` model.

---

## 8. Monthly Calendar Availability Overview

**GET** `/api/inspection/calendar/`

Returns high-level status for every day in a given month. Useful for datepicker widgets.

### Query Parameters
- `month` (int, optional): 1–12 (defaults to current month)
- `year` (int, optional): (defaults to current year)
- `city` (string, optional): Filter by field agent territory (e.g. `Bhubaneswar`)

### Request
```http
GET /api/inspection/calendar/?city=Bhubaneswar&month=10&year=2026
```

### Response — 200 OK
```json
{
  "month": 10,
  "year": 2026,
  "city": "Bhubaneswar",
  "total_days": 31,
  "calendar": [
    {
      "date": "2026-10-01",
      "weekday": 3,
      "is_open": true,
      "open_slots_count": 8,
      "reason": null
    },
    {
      "date": "2026-10-02",
      "weekday": 4,
      "is_open": false,
      "open_slots_count": 0,
      "reason": "Gandhi Jayanti Holiday"
    }
  ]
}
```

---

## 9. Day Slots Real-Time Availability (Slot Picker)

**GET** `/api/inspection/slots-available/`

Generates all configured time slots for a specific date, factoring in 5-tier precedence rules, active site visits, travel cooldown gap buffers, working roster, and 15-minute checkout holds.

### Query Parameters
- `date` (string, required): `YYYY-MM-DD`
- `city` (string, optional): Filter agents by city

### Request
```http
GET /api/inspection/slots-available/?city=Bhubaneswar&date=2026-10-05
```

### Response — 200 OK
```json
{
  "date": "2026-10-05",
  "city": "Bhubaneswar",
  "total_slots": 8,
  "available_slots": 7,
  "slots": [
    {
      "slot_start": "2026-10-05T09:00:00+05:30",
      "slot_end": "2026-10-05T10:00:00+05:30",
      "display_text": "09:00 AM - 10:00 AM",
      "is_available": true,
      "free_inspectors": 3,
      "reason": null
    },
    {
      "slot_start": "2026-10-05T13:00:00+05:30",
      "slot_end": "2026-10-05T14:00:00+05:30",
      "display_text": "01:00 PM - 02:00 PM",
      "is_available": false,
      "free_inspectors": 0,
      "reason": "Official Lunch Break"
    }
  ]
}
```

---

## 9b. Temporary 15-Minute Slot Hold Lock (Pre-Checkout Reservation)

Places a temporary 15-minute checkout hold reservation on a slot.
Locks capacity so no concurrent user can claim this slot while the customer reviews instructions or completes payment.

### Acquire Hold
**POST** `/api/inspection/slots/hold/`
- **Access**: Public / Authenticated

#### Request
```json
{
  "listing_id": "LST2609260001",
  "slot_start": "2026-10-05T10:00:00+05:30",
  "slot_end": "2026-10-05T11:00:00+05:30",
  "buyer_name": "Ramesh Owner",
  "buyer_mobile": "9876543210"
}
```

#### Response — 201 Created
```json
{
  "success": true,
  "hold_id": 42,
  "slot_start": "2026-10-05T10:00:00+05:30",
  "slot_end": "2026-10-05T11:00:00+05:30",
  "hold_expires_at": "2026-10-05T10:15:00+05:30",
  "expires_in_seconds": 900,
  "message": "Slot successfully reserved for 15 minutes."
}
```

### Release Hold (Cancel Pre-Checkout)
**POST** `/api/inspection/slots/{hold_id}/release-hold/`
- **Access**: Public / Authenticated

#### Response — 200 OK
```json
{
  "success": true,
  "message": "Slot reservation released successfully."
}
```

---

## 10. Admin Manual Assignment & Force Override

**POST** `/api/inspection/slots/{id}/admin-assign/`

Allows administrators to manually assign or change the field inspector for any visit. Warns if the chosen inspector has a time clash unless `force=true`.

- **Access**: Admin only (`role="ADMIN"`)

### Request
```json
{
  "agent_id": 4,
  "force": false,
  "note": "Assigned based on customer language preference."
}
```

### Response (Conflict Warning — 400 Bad Request)
```json
{
  "success": false,
  "warning": true,
  "is_busy": true,
  "detail": "Inspector Rahul is already booked on another visit (LST001 at 10:00 AM). Send force=true to override."
}
```

### Response (Forced / Successful — 200 OK)
```json
{
  "success": true,
  "message": "Successfully assigned Rahul to LST001.",
  "assigned_agent_id": 4,
  "was_forced": true
}
```

---

## 11. Reschedule Inspection Slot

**POST** `/api/inspection/slots/{id}/reschedule/`

Reschedules an inspection visit to a new time window.
- **Advance Notice Policy**: Non-admin users (property owners / customers) must provide **at least 2 hours advance notice** before the currently scheduled inspection time. If requested under 2 hours, returns `400 Bad Request` with code `"ADVANCE_NOTICE_REQUIRED"`. Admins may override anytime.
- Retains the previously assigned inspector if free at the new time.
- If the original inspector is occupied, auto-assigns another free agent.
- If no inspectors are free, rejects the reschedule and preserves the original booking.

- **Access**: Admin or Property Owner

### Request
```json
{
  "new_slot_start": "2026-10-06T15:00:00+05:30",
  "new_slot_end": "2026-10-06T16:00:00+05:30"
}
```

### Response — 200 OK
```json
{
  "success": true,
  "message": "Inspection rescheduled successfully.",
  "assigned_agent": "Rahul Sharma",
  "slot_start": "2026-10-06T15:00:00+05:30",
  "slot_end": "2026-10-06T16:00:00+05:30"
}
```

---

## 12. Inspector Check-In & Complete

### Check-in at Site
**POST** `/api/inspection/slots/{id}/check-in/`
- Records `actual_check_in` timestamp.
- Sets status to `in_progress`.
- **Access**: Assigned Field Agent or Admin

### Complete Inspection
**POST** `/api/inspection/slots/{id}/complete/`
- Records `actual_check_out` timestamp.
- Sets status to `completed`.
- Automatically marks the linked `PropertyListing` as `is_verified=True` and `verification_status="verified"`.
- Triggers the configured cooldown gap buffer after visit completion.
- **Access**: Assigned Field Agent or Admin

---

## 13. Inspection Assignment Audit Logs

**GET** `/api/inspection/assignment-logs/?slot_id={id}`

Returns complete historical log of all assignments, auto-assignments, admin force overrides, reschedules, and absence cascade reallocations.

- **Access**: Admin only

---

## 14. Listing Verification Post-Payment Flow

**POST** `/api/listings/properties/{listing_id}/book-inspection-slot/`

Invoked by the property owner after paying the admin-generated verification payment link.

### Request
```json
{
  "scheduled_datetime": "2026-10-05T10:00:00+05:30",
  "slot_start": "2026-10-05T10:00:00+05:30",
  "slot_end": "2026-10-05T11:00:00+05:30",
  "remarks": "Please call before arrival."
}
```

### Workflow
1. Verifies that `verification_fee_paid == True`.
2. Validates slot timing.
3. Automatically assigns an available field inspector (Creator priority $\rightarrow$ Territory match $\rightarrow$ Least jobs today $\rightarrow$ Random tie-break).
4. Creates audit log and dispatches notifications to owner, inspector, and admins.

---

## 15. Slot Cancellation & Integrity Rules

### Cancel an Inspection Slot
**POST** `/api/inspection/slots/{id}/cancel/`

Allows the listing owner, buyer, or admin to cancel an inspection slot.
- **Advance Notice**: Requires at least 2 hours advance notice before the scheduled inspection time for non-admins.
- **Listing Reset**: For owner verification bookings, resets the property listing's `verification_status` to `"pending_inspection"` (or `"unverified"`), clearing `assigned_agent` and `slot_booking_datetime` to allow clean rebooking.
- **Access**: Listing Owner, Buyer, Assigned Inspector, or Admin.

#### Request Body
```json
{
  "reason": "Change of schedule by owner."
}
```

#### Response — 200 OK
```json
{
  "message": "Inspection slot cancelled successfully.",
  "slot": {
    "id": 1,
    "status": "cancelled",
    "remarks": "Morning visit preferred.\nCancellation Reason: Change of schedule by owner."
  }
}
```

### Scheduling Integrity & Guardrails
1. **Generic Slots Payment Gate**: Calling generic `POST /api/inspection/slots/` as an `OWNER` requires `verification_fee_paid=True` on the property listing to prevent bypassing the verification fee.
2. **Completed Slot Protection**: Once an inspection is `completed`, `in_progress`, or `cancelled`, it cannot be rescheduled via `/reschedule/` (returns `400 Bad Request`).

---

## 16. Role-Tailored Notification System & Action Routes

Inspection events trigger multi-channel notifications (Push via FCM, In-App Notification Inbox, and Webhooks) through `Inspection/notifications/service.py`. Notifications are dynamically customized based on the recipient's role:

| Recipient Role | Event | Notification Title & Content | Deep-Link `action_url` |
|---|---|---|---|
| **CityNest Field Agent** | `inspection_booked` | **New Verification Assigned 📍**<br/>Displays listing title, ID, scheduled time, full address, and owner's name with contact number (📞). | `/agent/properties/{listing_id}` |
| **CityNest Field Agent** | `inspection_status_changed` (`rescheduled`) | **Inspection Rescheduled 🕒**<br/>Notifies agent that visit was moved to a new date/time. | `/agent/properties/{listing_id}` |
| **CityNest Field Agent** | `inspection_status_changed` (`cancelled`) | **Inspection Cancelled ⚠️**<br/>Alerts agent that scheduled visit was cancelled by owner/admin. | `/agent/properties/{listing_id}` |
| **CityNest Field Agent** | `inspection_reminder` | **Inspection Reminder (24h / 1h) ⏰**<br/>Includes owner contact and slot time for easy navigation. | `/agent/properties/{listing_id}` |
| **Property Owner** | `inspection_booked` | **Inspection Visit Scheduled 📅**<br/>Displays assigned field agent's name and contact number (📞) with accessibility reminder. | `/owner/properties/{listing_id}` |
| **Property Owner** | `inspection_status_changed` (`in_progress`) | **Inspector On-Site 📍**<br/>Notifies owner that the agent has arrived at the property and started the verification checklist. | `/owner/properties/{listing_id}` |
| **Property Owner** | `inspection_status_changed` (`completed`) | **Property Verified Successfully! 🎉**<br/>Informs owner that verification was completed, routing them directly to listing payment checkout. | `/owner/properties/{listing_id}/payment-page` |
| **Property Owner** | `inspection_status_changed` (`rescheduled`) | **Inspection Rescheduled 🕒**<br/>Confirms updated appointment time. | `/owner/properties/{listing_id}` |
| **Property Owner** | `inspection_reminder` | **Inspection Visit Reminder (24h / 1h) ⏰**<br/>Prompts owner to ensure someone is present on-site. | `/owner/properties/{listing_id}` |
| **Platform Admin** | All events | Administrative summary with slot ID, status, and assigned agent. | `/admin/inspection/queue/` |

3. **Dual Reminders (24h & 1h)**: Tracked independently via `timing_label` in `InspectionReminder`. Both the assigned inspector and the listing owner receive FCM and In-App notification reminders.
4. **Agent Deletion Cascade**: Deleting an agent reallocates their upcoming scheduled visits to other available inspectors in the city.
