# AvailabilityConfig — Agent Availability API

Base URL: `/api/availability/`

All endpoints require a JWT access token in the `Authorization` header.

```
Authorization: Bearer <access_token>
```

Agents are identified by `user_id` (e.g. `"CNA2407260001"`), not numeric id, in both request bodies and URL paths.

---

## Role-Based Access Summary

| Endpoint | Admin | Non-Admin |
|----------|-------|-----------|
| GET /agent-availability/ | All records | Own records only |
| POST /agent-availability/ | Create for any agent | Create for self only (`agent` in body is ignored/overridden) |
| GET /agent-availability/{id}/ | Any record | Own record only (403 otherwise) |
| PUT/PATCH /agent-availability/{id}/ | Any record | Own record only (`agent` locked to self) |
| DELETE /agent-availability/{id}/ | Any record | Own record only |
| GET /agent-availability/status/ | Yes | No (403) |
| POST /agent-availability/bulk/ | Any `agent_id` | Own `agent_id` only (403 otherwise) |
| GET /agent-availability/agents/{agent_id}/history/ | Any agent | Own `agent_id` only (403 otherwise) |
| GET /agent-availability/all/ | Yes | No (403) |
| GET /slots/ | Public / Authenticated | Dynamic inspection slot availability calculation based on agent presence |
| GET /agent-availability/weekly-schedule/ | Admin | Agent sees own weekly recurring schedule |
| POST /agent-availability/weekly-schedule/ | Admin | Agent updates own weekly recurring shift schedule |

"Admin" means `request.user.role == "ADMIN"`.

---

## Availability Object

```json
{
  "id": 9,
  "agent": "CNA2407260003",
  "agent_detail": {
    "user_id": "CNA2407260003",
    "name": "Agent One",
    "mobile_number": "9000000002"
  },
  "date": "2026-07-24",
  "start_time": "09:00:00",
  "end_time": "18:00:00",
  "availability_status": "present",
  "remarks": null,
  "created": "2026-07-24T15:16:36.802355+05:30",
  "updated": "2026-07-24T15:16:36.802421+05:30"
}
```

| Field | Type | Notes |
|-------|------|-------|
| id | integer | Read-only |
| agent | string | Agent's `user_id`. Required on create. Non-admins can only set/keep their own. |
| agent_detail | object | Read-only nested `{user_id, name, mobile_number}` |
| date | date | Required. Cannot be in the past. |
| start_time | time | Optional |
| end_time | time | Optional. If both times given, must be after `start_time`. |
| availability_status | string | Required. One of `present`, `absent`, `half_day`, `on_leave`. |
| remarks | string | Optional |
| created | datetime | Read-only |
| updated | datetime | Read-only |

At most one record may exist per `(agent, date)` pair.

---

## 1. List Availability Records

**GET** `/api/availability/agent-availability/`

Admins get every record; non-admins get only their own.

### Request
```http
GET /api/availability/agent-availability/
Authorization: Bearer <token>
```

### Response — 200 OK
```json
[
  { "id": 9, "agent": "CNA2407260003", "date": "2026-07-24", "availability_status": "present", "...": "..." }
]
```

---

## 2. Create Availability Record

**POST** `/api/availability/agent-availability/`

### Request
```http
POST /api/availability/agent-availability/
Authorization: Bearer <token>
Content-Type: application/json
```
```json
{
  "agent": "CNA2407260003",
  "date": "2026-07-24",
  "start_time": "09:00:00",
  "end_time": "18:00:00",
  "availability_status": "present"
}
```

If the caller is not an admin, `agent` is ignored and always set to the caller's own `user_id`.

### Response — 201 Created
```json
{
  "id": 9,
  "agent": "CNA2407260003",
  "agent_detail": { "user_id": "CNA2407260003", "name": "Agent One", "mobile_number": "9000000002" },
  "date": "2026-07-24",
  "start_time": "09:00:00",
  "end_time": "18:00:00",
  "availability_status": "present",
  "remarks": null,
  "created": "2026-07-24T15:16:36.802355+05:30",
  "updated": "2026-07-24T15:16:36.802421+05:30"
}
```

### Error Responses

**400** — past date:
```json
{ "date": ["Date cannot be in the past."] }
```

**400** — bad time order:
```json
{ "end_time": ["end_time must be later than start_time."] }
```

**400** — duplicate `(agent, date)`:
```json
{ "non_field_errors": ["An availability record already exists for this agent on this date."] }
```

**400** — invalid status:
```json
{ "availability_status": ["\"on_break\" is not a valid choice."] }
```

---

## 3. Retrieve Single Record

**GET** `/api/availability/agent-availability/{id}/`

### Request
```http
GET /api/availability/agent-availability/9/
Authorization: Bearer <token>
```

### Response — 200 OK
Same shape as the Availability Object above.

### Error Responses

**404**: `{ "detail": "Availability record not found" }`
**403**: `{ "detail": "You do not have access to this availability record." }`

---

## 4. Update Record (Full / Partial)

**PUT** or **PATCH** `/api/availability/agent-availability/{id}/`

`PUT` requires the full writable field set; `PATCH` accepts a subset.

### Request
```http
PATCH /api/availability/agent-availability/9/
Authorization: Bearer <token>
Content-Type: application/json
```
```json
{ "availability_status": "half_day", "remarks": "Left early" }
```

### Response — 200 OK
Full updated object (same shape as create response).

Same 400/403/404 errors as Create/Retrieve. Non-admins cannot reassign `agent` to someone else — it's silently forced back to their own `user_id`.

---

## 5. Delete Record

**DELETE** `/api/availability/agent-availability/{id}/`

### Request
```http
DELETE /api/availability/agent-availability/9/
Authorization: Bearer <token>
```

### Response — 200 OK
```json
{ "message": "Availability record deleted successfully." }
```

Same 403/404 errors as Retrieve.

---

## 6. Agent Availability Status (Admin Only)

**GET** `/api/availability/agent-availability/status/?date=YYYY-MM-DD`

Returns every `CITY_NEST_AGENT`'s status for the given date (defaults to today if `date` is omitted). An agent with no record for the date is reported as unavailable.

### Request
```http
GET /api/availability/agent-availability/status/?date=2026-07-24
Authorization: Bearer <admin_access_token>
```

### Response — 200 OK
```json
{
  "date": "2026-07-24",
  "agents": [
    {
      "agent": { "user_id": "CNA2407260003", "name": "Agent One", "mobile_number": "9000000002" },
      "availability_status": "present",
      "start_time": "09:00:00",
      "end_time": "18:00:00",
      "is_busy": false,
      "is_free": true
    },
    {
      "agent": { "user_id": "CNA2407260004", "name": "Agent Two", "mobile_number": "9000000003" },
      "availability_status": "absent",
      "start_time": null,
      "end_time": null,
      "is_busy": true,
      "is_free": false
    }
  ]
}
```

`is_free` is `true` only when `availability_status` is `present`; `absent`, `half_day`, `on_leave`, and "no record for this date" are all reported as busy/unavailable.

### Error Responses

**400** — bad date: `{ "date": "Invalid date format, expected YYYY-MM-DD." }`
**403**: `{ "detail": "You do not have permission to perform this action." }`

---

## 7. Bulk Create Availability

**POST** `/api/availability/agent-availability/bulk/`

Creates multiple records for one agent in a single request. Each entry is validated and processed independently — one bad or duplicate entry does not fail the others.

### Request
```http
POST /api/availability/agent-availability/bulk/
Authorization: Bearer <token>
Content-Type: application/json
```
```json
{
  "agent_id": "CNA2407260003",
  "availability_entries": [
    { "date": "2026-08-03", "availability_status": "present" },
    { "date": "2026-08-04", "start_time": "09:00:00", "end_time": "18:00:00", "availability_status": "present" },
    { "date": "2026-08-05", "availability_status": "on_leave", "remarks": "Family function" }
  ]
}
```

Non-admins may only submit their own `agent_id`.

### Response — 200 OK
```json
{
  "created": 2,
  "skipped": 1,
  "failed": 0,
  "errors": []
}
```

- **created** — new records saved successfully.
- **skipped** — entries whose `(agent, date)` already had a record (not treated as a failure).
- **failed** — entries that failed validation (bad shape, invalid status, past date, bad time order); details in `errors`.

### Response — With Failures
```json
{
  "created": 1,
  "skipped": 1,
  "failed": 1,
  "errors": [
    {
      "index": 2,
      "date": "2026-08-05",
      "errors": { "availability_status": ["\"not_a_status\" is not a valid choice."] }
    }
  ]
}
```

### Error Responses

**400** — missing `agent_id` or `availability_entries`:
```json
{ "detail": "agent_id and availability_entries (list) are required." }
```

**404**: `{ "detail": "Agent not found." }`
**403**: `{ "detail": "You can only submit availability for your own agent_id." }`

---

## 8. Agent Availability History

**GET** `/api/availability/agent-availability/agents/{agent_id}/history/?date_from=&date_to=`

Both `date_from` and `date_to` are optional and inclusive.

### Request
```http
GET /api/availability/agent-availability/agents/CNA2407260003/history/?date_from=2026-07-01&date_to=2026-07-31
Authorization: Bearer <token>
```

### Response — 200 OK
```json
[
  { "id": 9, "agent": "CNA2407260003", "date": "2026-07-24", "availability_status": "present", "...": "..." }
]
```

### Error Responses

**400** — bad date: `{ "date_from": "Invalid date format, expected YYYY-MM-DD." }`
**404**: `{ "detail": "Agent not found." }`
**403**: `{ "detail": "You do not have access to this agent's availability history." }`

---

## 9. All Agents Availability (Admin Only)

**GET** `/api/availability/agent-availability/all/`

Filter with **one** of:
- `?period=weekly` — Monday–Sunday of the current week
- `?period=monthly` — 1st–last day of the current month
- `?date_from=&date_to=` — custom inclusive range (takes priority over `period` if both given)
- No filter — every record

### Request
```http
GET /api/availability/agent-availability/all/?period=weekly
Authorization: Bearer <admin_access_token>
```

### Response — 200 OK
```json
[
  { "id": 9, "agent": "CNA2407260003", "date": "2026-07-24", "availability_status": "present", "...": "..." },
  { "id": 10, "agent": "CNA2407260004", "date": "2026-07-25", "availability_status": "present", "...": "..." }
]
```

### Error Responses

**400** — bad `period`: `{ "period": "Must be 'weekly' or 'monthly'." }`
**403**: `{ "detail": "You do not have permission to perform this action." }`

---

## Common Error Responses (All Endpoints)

**401 Unauthorized** — missing/expired token:
```json
{ "detail": "Authentication credentials were not provided." }
```

---

## Business Rules

- An agent is only assignable to work if their record for that date has `availability_status = "present"`. No record for a date means unavailable.
- If a record has `start_time`/`end_time` set, any assignment should fall within that window.
- `absent` and `on_leave` agents cannot be assigned to anything.
- These rules are implemented as reusable helpers in `AvailabilityConfig/services.py` (`is_agent_available()`, `get_agent_daily_status()`) for other modules to call — they are not currently wired into any assignment flow elsewhere in the codebase.
- `AvailabilityConfig/services.py` also exposes `apply_leave_approval(agent, date, remarks)` as a ready-made hook for a future leave-management module: it upserts the agent's record for that date to `on_leave` with no working hours. Nothing in the codebase calls it yet.

## Notification on Absence

When a record's `availability_status` transitions **into** `absent` (on create, or on update from a different status), all active admins (`role="ADMIN"`) are notified via FCM push, in-app inbox alerts, and configured webhooks. Additionally, an automatic cascade reassignment is triggered (`reassign_absent_agent_bookings()`), moving all scheduled visits on that date to available field agents in the same territory.

---

## 10. Platform Business Hours Configuration

Manages the core operational hours, slot durations, cooldown buffer, and payment hold TTL configured dynamically by platform administrators.

### Retrieve Business Hours
**GET** `/api/availability/business-hours/`
- **Access**: Public / Authenticated

#### Response — 200 OK
```json
{
  "id": 1,
  "business_start_time": "09:00:00",
  "business_end_time": "17:00:00",
  "slot_duration_minutes": 60,
  "cooldown_gap_minutes": 30,
  "payment_hold_minutes": 15,
  "is_active": true,
  "created_at": "2026-09-25T10:00:00Z",
  "updated_at": "2026-09-25T10:00:00Z"
}
```

### Update Business Hours
**PUT / PATCH** `/api/availability/business-hours/`
- **Access**: Admin only (`role="ADMIN"`)

#### Request
```json
{
  "business_start_time": "08:00:00",
  "business_end_time": "18:00:00",
  "slot_duration_minutes": 45,
  "cooldown_gap_minutes": 15,
  "payment_hold_minutes": 15
}
```

---

## 11. Weekday Operating Rules

Configures open/closed status and custom hours per weekday (e.g. Sunday closed, Saturday half-day).

### List All Weekday Rules
**GET** `/api/availability/weekday-rules/`
- **Access**: Public / Authenticated

#### Response — 200 OK
```json
[
  {
    "id": 1,
    "weekday": 0,
    "weekday_name": "Monday",
    "is_open": true,
    "custom_start_time": null,
    "custom_end_time": null
  },
  {
    "id": 7,
    "weekday": 6,
    "weekday_name": "Sunday",
    "is_open": false,
    "custom_start_time": null,
    "custom_end_time": null
  }
]
```

### Update Weekday Rules (Bulk / Single)
**PUT** `/api/availability/weekday-rules/`
- **Access**: Admin only

#### Request
```json
{
  "rules": [
    {
      "weekday": 6,
      "is_open": false
    },
    {
      "weekday": 5,
      "is_open": true,
      "custom_start_time": "10:00:00",
      "custom_end_time": "14:00:00"
    }
  ]
}
```

---

## 12. Date Rules (Holidays & Special Open Days)

Configures specific calendar dates as holidays (closed) or special working days with custom operating hours.

### List Date Rules
**GET** `/api/availability/date-rules/?year=2026&month=10`
- **Access**: Public / Authenticated

### Create Date Rule
**POST** `/api/availability/date-rules/`
- **Access**: Admin only

#### Request
```json
{
  "date": "2026-10-02",
  "is_open": false,
  "reason": "Gandhi Jayanti Holiday"
}
```

### Delete Date Rule
**DELETE** `/api/availability/date-rules/{id}/`
- **Access**: Admin only

---

## 13. Slot Override Rules (Global & Inspector Blocks)

Enables surgical blocking or opening of specific time windows globally (e.g., Team Lunch, Company All-Hands) or per individual inspector.

### List Overrides
**GET** `/api/availability/slot-overrides/?rule_type=global`
- **Access**: Admin / Field Agent

### Create Slot Override
**POST** `/api/availability/slot-overrides/`
- **Access**: Admin only

#### Request (Global Block)
```json
{
  "rule_type": "global",
  "action": "block",
  "start_time": "13:00:00",
  "end_time": "14:00:00",
  "reason": "Daily Lunch Break"
}
```

#### Request (Inspector-Specific Block)
```json
{
  "rule_type": "inspector",
  "inspector": 4,
  "action": "block",
  "date": "2026-09-28",
  "start_time": "10:00:00",
  "end_time": "12:00:00",
  "reason": "Doctor appointment"
}
```

### Delete Slot Override
**DELETE** `/api/availability/slot-overrides/{id}/`
- **Access**: Admin only

---

## 14. 5-Tier Rule Precedence Engine

When evaluating whether any time slot is open for inspection booking, the platform enforces strict 5-tier hierarchical precedence:

| Tier | Level | Description | Behavior |
|:---:|:---|:---|:---|
| **1** | **Inspector Override** | Specific inspector block or open rule | Overrides all global rules for this agent |
| **2** | **Global Slot Override** | Global block/open for all agents (e.g. Lunch) | Blocks the slot across the entire platform |
| **3** | **Date Rule** | Calendar holiday or special date | Closes the entire day or restricts hours |
| **4** | **Weekday Rule** | Weekly recurring rules (e.g. Sunday closed) | Closes weekday or restricts hours |
| **5** | **Default Business Hours** | Base configuration in `BusinessHoursConfig` | Defines standard operating window |
