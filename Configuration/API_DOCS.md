# Configuration — Property Lookup API

Base URL: `/api/property/config/`

All endpoints require a JWT access token belonging to an **admin** user (`is_staff` — i.e. `is_admin=True` or `is_superuser=True`).

```
Authorization: Bearer <admin_access_token>
```

---

## Resources

Every resource below follows the exact same CRUD shape: a **list/create** endpoint and a **detail** endpoint (retrieve/update/delete). Only the model fields differ. See [Common Request/Response Patterns](#common-requestresponse-patterns) for the shared shape, and the per-resource sections for field tables and one worked example each.

| # | Resource | Base Path | Unique Field | Extra Fields |
|---|----------|-----------|--------------|---------------|
| 1 | Property Type | `property-types/` | `property_type_name` | — |
| 2 | Unit Type | `unit-types/` | `unit_value` | — |
| 3 | Furnishing | `furnishings/` | `furnishing_name` | — |
| 4 | Facing | `facings/` | `facing_name` | — |
| 5 | Amenity | `amenities/` | `amenity_name` | `icon` (image upload) |
| 6 | Listing Type | `listing-types/` | `type_name` | — |
| 7 | Possession Type | `possession-types/` | `type_name` | — |
| 8 | Parking Type | `parking-types/` | `type_name` | — |

Every resource also has: `id` (read-only), `description` (optional, nullable), `status` (boolean, default `true`), and timestamps (read-only). Timestamp field names differ by resource — see the table in each section.

---

## Common Request/Response Patterns

### List

```http
GET /api/property/config/{base-path}/
Authorization: Bearer <admin_access_token>
```

**200 OK**

```json
[
  { "id": 1, "...": "...", "status": true, "...created/updated...": "..." }
]
```

### Create

```http
POST /api/property/config/{base-path}/
Authorization: Bearer <admin_access_token>
Content-Type: application/json
```

Body: the resource's name field (required) + optional `description` and `status` (defaults to `true` if omitted).

**201 Created** — the created object, same shape as a list item.

**400 Bad Request** — name field missing:
```json
{ "<name_field>": ["This field is required."] }
```

**400 Bad Request** — duplicate name (each resource enforces uniqueness on its name field):
```json
{ "<name_field>": ["<resource> config with this <name field> already exists."] }
```

### Retrieve Single

```http
GET /api/property/config/{base-path}/{id}/
Authorization: Bearer <admin_access_token>
```

**200 OK** — the object.

**404 Not Found**
```json
{ "detail": "<Resource> not found" }
```

### Full Update

```http
PUT /api/property/config/{base-path}/{id}/
Authorization: Bearer <admin_access_token>
Content-Type: application/json
```

Body: all writable fields (name field required, same as create). **200 OK** — the updated object. Same 400/404 errors as above.

### Partial Update

```http
PATCH /api/property/config/{base-path}/{id}/
Authorization: Bearer <admin_access_token>
Content-Type: application/json
```

Body: only the fields to change, e.g. `{ "status": false }` to deactivate without deleting. **200 OK** — the updated object.

### Delete

```http
DELETE /api/property/config/{base-path}/{id}/
Authorization: Bearer <admin_access_token>
```

**200 OK**
```json
{ "message": "<Resource> deleted successfully." }
```

**404 Not Found** — same shape as Retrieve.

### Common Errors (All Endpoints)

**401 Unauthorized** — missing/invalid token:
```json
{ "detail": "Authentication credentials were not provided." }
```

**403 Forbidden** — authenticated but not an admin:
```json
{ "detail": "You do not have permission to perform this action." }
```

---

## 1. Property Type — `property-types/`

| Field | Type | Notes |
|-------|------|-------|
| property_type_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created_at | datetime | Read-only |
| updated_at | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/property-types/
```
```json
{ "property_type_name": "Apartment", "description": "Multi-unit residential", "status": true }
```

**201 Created**
```json
{
  "id": 1,
  "property_type_name": "Apartment",
  "description": "Multi-unit residential",
  "status": true,
  "created_at": "2026-07-24T10:53:22.619191+05:30",
  "updated_at": "2026-07-24T10:53:22.619236+05:30"
}
```

Duplicate error: `{"property_type_name": ["property type config with this property type name already exists."]}`

---

## 2. Unit Type — `unit-types/`

| Field | Type | Notes |
|-------|------|-------|
| unit_value | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created_at | datetime | Read-only |
| updated_at | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/unit-types/
```
```json
{ "unit_value": "Sq.Ft", "description": "Square feet", "status": true }
```

**201 Created**
```json
{
  "id": 1,
  "unit_value": "Sq.Ft",
  "description": "Square feet",
  "status": true,
  "created_at": "2026-07-24T10:53:22.619191+05:30",
  "updated_at": "2026-07-24T10:53:22.619236+05:30"
}
```

Duplicate error: `{"unit_value": ["unit type config with this unit value already exists."]}`

---

## 3. Furnishing — `furnishings/`

| Field | Type | Notes |
|-------|------|-------|
| furnishing_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/furnishings/
```
```json
{ "furnishing_name": "Semi-Furnished", "description": "Basic fittings included", "status": true }
```

**201 Created**
```json
{
  "id": 1,
  "furnishing_name": "Semi-Furnished",
  "description": "Basic fittings included",
  "status": true,
  "created": "2026-07-24T11:03:55.919626+05:30",
  "updated": "2026-07-24T11:03:55.919712+05:30"
}
```

Duplicate error: `{"furnishing_name": ["furnishing config with this furnishing name already exists."]}`

---

## 4. Facing — `facings/`

| Field | Type | Notes |
|-------|------|-------|
| facing_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/facings/
```
```json
{ "facing_name": "North", "description": "North-facing entrance", "status": true }
```

**201 Created**
```json
{
  "id": 1,
  "facing_name": "North",
  "description": "North-facing entrance",
  "status": true,
  "created": "2026-07-24T11:28:41.919693+05:30",
  "updated": "2026-07-24T11:28:41.919774+05:30"
}
```

Duplicate error: `{"facing_name": ["facing config with this facing name already exists."]}`

---

## 5. Amenity — `amenities/`

| Field | Type | Notes |
|-------|------|-------|
| amenity_name | string | Required, unique |
| icon | image file | Optional. Upload via `multipart/form-data`. Serialized as an absolute URL. |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

Use `multipart/form-data` when uploading `icon`; `application/json` is fine if omitting it. On `PUT`/`PATCH`, omitting `icon` leaves the existing icon unchanged — it is only replaced when a new file is sent.

### Example — Create (no icon)

```http
POST /api/property/config/amenities/
Content-Type: application/json
```
```json
{ "amenity_name": "Swimming Pool", "description": "Outdoor pool", "status": true }
```

**201 Created**
```json
{
  "id": 1,
  "amenity_name": "Swimming Pool",
  "icon": null,
  "description": "Outdoor pool",
  "status": true,
  "created": "2026-07-24T11:33:39.553835+05:30",
  "updated": "2026-07-24T11:33:39.553898+05:30"
}
```

### Example — Upload Icon (PATCH)

```http
PATCH /api/property/config/amenities/1/
Content-Type: multipart/form-data

icon = <file>
```

**200 OK**
```json
{
  "id": 1,
  "amenity_name": "Swimming Pool",
  "icon": "http://<host>/media/amenities/icons/icon_o1PB1fG.png",
  "description": "Outdoor pool",
  "status": true,
  "created": "2026-07-24T11:33:39.553835+05:30",
  "updated": "2026-07-24T11:34:47.236295+05:30"
}
```

Duplicate error: `{"amenity_name": ["amenities config with this amenity name already exists."]}`

---

## 6. Listing Type — `listing-types/`

| Field | Type | Notes |
|-------|------|-------|
| type_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/listing-types/
```
```json
{ "type_name": "Sale" }
```

**201 Created**
```json
{
  "id": 1,
  "type_name": "Sale",
  "description": null,
  "status": true,
  "created": "2026-07-24T11:41:04.456492+05:30",
  "updated": "2026-07-24T11:41:04.456546+05:30"
}
```

Duplicate error: `{"type_name": ["listing type config with this type name already exists."]}`

---

## 7. Possession Type — `possession-types/`

| Field | Type | Notes |
|-------|------|-------|
| type_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/possession-types/
```
```json
{ "type_name": "Ready to Move" }
```

**201 Created**
```json
{
  "id": 1,
  "type_name": "Ready to Move",
  "description": null,
  "status": true,
  "created": "2026-07-24T11:47:43.720256+05:30",
  "updated": "2026-07-24T11:47:43.720298+05:30"
}
```

Duplicate error: `{"type_name": ["possession type config with this type name already exists."]}`

---

## 8. Parking Type — `parking-types/`

| Field | Type | Notes |
|-------|------|-------|
| type_name | string | Required, unique |
| description | string | Optional, nullable |
| status | boolean | Optional, default `true` |
| created | datetime | Read-only |
| updated | datetime | Read-only |

### Example — Create

```http
POST /api/property/config/parking-types/
```
```json
{ "type_name": "Covered" }
```

**201 Created**
```json
{
  "id": 1,
  "type_name": "Covered",
  "description": null,
  "status": true,
  "created": "2026-07-24T11:54:42.280327+05:30",
  "updated": "2026-07-24T11:54:42.280370+05:30"
}
```

Duplicate error: `{"type_name": ["parking type config with this type name already exists."]}`

---

## 9. Hero Section Horizontal Scroll Images — `hero-images/`

Mounted under `/api/admin/configuration/`, `/api/admin/config/`, `/api/configuration/`, and `/api/property/config/`.

| Field | Type | Notes |
|-------|------|-------|
| image | file (ImageField) | Required on create (`.jpg`, `.jpeg`, `.png`, `.webp`, `.avif`, max 10 MB). Aliases: `file`, `hero_image`, `heroImage` |
| image_url | string (URL) | Read-only absolute URL |
| status | boolean | Optional, default `true` (aliases: `is_active`, `isActive`) |
| created_at | datetime | Read-only |
| updated_at | datetime | Read-only |

### Endpoints
- `GET /api/admin/configuration/hero-images/` — List all hero images (optional `?status=true|false`)
- `POST /api/admin/configuration/hero-images/` — Upload a new hero scroll image (`multipart/form-data` with `image`)
- `GET / PUT / PATCH / DELETE /api/admin/configuration/hero-images/<id>/` — View, replace image / update `status`, or delete
- `POST / PATCH /api/admin/configuration/hero-images/<id>/toggle-status/` — Toggle active/inactive status
- `GET /api/configuration/hero-images/active/` — Public (`AllowAny`) endpoint returning only active (`status=true`) hero images (`{ "count": ..., "results": [...] }`)
- Included in `GET /api/configuration/summary/` under `"hero_images"` (active images only)

