# Location — Cities & Localities Master Data API

Base URL: `/api/locations/`

This app provides master data for **Cities** and **Localities/Areas**, used across property search filters, listing creation, agent city assignments, and analytics.

---

## Role-Based Access Summary

| Endpoint | Method | Public (Guest) | Buyer / Owner / Agent | Admin |
|---|---|---|---|---|
| `/cities/` | `GET` | ✅ Active cities | ✅ Active cities | ✅ All cities (with filters) |
| `/cities/` | `POST` | ❌ 401 | ❌ 403 | ✅ Create new city |
| `/cities/{id}/` | `GET` | ✅ City + localities | ✅ City + localities | ✅ City + localities |
| `/cities/{id}/` | `PUT/PATCH` | ❌ 401 | ❌ 403 | ✅ Update city |
| `/cities/{id}/image/` | `POST/DELETE` | ❌ 401 | ❌ 403 | ✅ Upload / delete cover image |
| `/cities/{id}/gallery/` | `GET/POST` | ✅ List gallery | ❌ 403 (POST) | ✅ Upload gallery images |
| `/localities/` | `GET` | ✅ Filtered list | ✅ Filtered list | ✅ All localities |
| `/localities/` | `POST` | ❌ 401 | ❌ 403 | ✅ Create locality (with cover image) |
| `/localities/{id}/` | `GET` | ✅ Locality detail | ✅ Locality detail | ✅ Locality detail |
| `/localities/{id}/` | `PUT/PATCH` | ❌ 401 | ❌ 403 | ✅ Update locality |
| `/localities/{id}/image/` | `POST/DELETE` | ❌ 401 | ❌ 403 | ✅ Upload / delete cover image |
| `/localities/{id}/gallery/` | `GET/POST` | ✅ List gallery | ❌ 403 (POST) | ✅ Upload gallery images |
| `/localities/{id}/` | `DELETE` | ❌ 401 | ❌ 403 | ✅ Delete locality |


---

## Data Models

### 1. City Object
```json
{
  "id": 1,
  "name": "Mumbai",
  "state": "Maharashtra",
  "slug": "mumbai",
  "latitude": "19.076090",
  "longitude": "72.877426",
  "is_active": true,
  "localities_count": 12,
  "created_at": "2026-09-08T14:00:00+05:30",
  "updated_at": "2026-09-08T14:00:00+05:30"
}
```

### 2. Locality Object
```json
{
  "id": 1,
  "city": 1,
  "city_name": "Mumbai",
  "city_state": "Maharashtra",
  "name": "Bandra West",
  "slug": "mumbai-bandra-west",
  "pincode": "400050",
  "is_active": true,
  "created_at": "2026-09-08T14:00:00+05:30",
  "updated_at": "2026-09-08T14:00:00+05:30"
}
```

---

## 1. List All Cities (Public Dropdown)

**GET** `/api/locations/cities/`

Returns active cities for frontend search dropdowns.

### Query Parameters (Optional)
- `?search=mumbai` — search by city or state name
- `?state=Maharashtra` — filter by state
- `?is_active=true` — Admin can query inactive cities too

### Response — 200 OK
```json
[
  {
    "id": 1,
    "name": "Mumbai",
    "state": "Maharashtra",
    "slug": "mumbai",
    "latitude": "19.076090",
    "longitude": "72.877426",
    "is_active": true,
    "localities_count": 14,
    "created_at": "2026-09-08T14:00:00+05:30",
    "updated_at": "2026-09-08T14:00:00+05:30"
  },
  {
    "id": 2,
    "name": "Bengaluru",
    "state": "Karnataka",
    "slug": "bengaluru",
    "latitude": "12.971598",
    "longitude": "77.594566",
    "is_active": true,
    "localities_count": 25,
    "created_at": "2026-09-08T14:00:00+05:30",
    "updated_at": "2026-09-08T14:00:00+05:30"
  }
]
```

---

## 2. Create City (Admin Only)

**POST** `/api/locations/cities/`

### Request Headers
```http
Authorization: Bearer <admin_token>
Content-Type: application/json
```

### Request Body
```json
{
  "name": "Pune",
  "state": "Maharashtra",
  "latitude": 18.520430,
  "longitude": 73.856743,
  "is_active": true
}
```

### Response — 201 Created
```json
{
  "id": 3,
  "name": "Pune",
  "state": "Maharashtra",
  "slug": "pune",
  "latitude": "18.520430",
  "longitude": "73.856743",
  "is_active": true,
  "localities": [],
  "created_at": "2026-09-08T14:05:00+05:30",
  "updated_at": "2026-09-08T14:05:00+05:30"
}
```

---

## 3. Get City Details (With Nested Localities)

**GET** `/api/locations/cities/{id}/`

### Response — 200 OK
```json
{
  "id": 1,
  "name": "Mumbai",
  "state": "Maharashtra",
  "slug": "mumbai",
  "latitude": "19.076090",
  "longitude": "72.877426",
  "is_active": true,
  "localities": [
    {
      "id": 1,
      "city": 1,
      "city_name": "Mumbai",
      "city_state": "Maharashtra",
      "name": "Bandra West",
      "slug": "mumbai-bandra-west",
      "pincode": "400050",
      "is_active": true
    },
    {
      "id": 2,
      "city": 1,
      "city_name": "Mumbai",
      "city_state": "Maharashtra",
      "name": "Andheri East",
      "slug": "mumbai-andheri-east",
      "pincode": "400069",
      "is_active": true
    }
  ],
  "created_at": "2026-09-08T14:00:00+05:30",
  "updated_at": "2026-09-08T14:00:00+05:30"
}
```

---

## 4. List Localities (Public / Filterable)

**GET** `/api/locations/localities/`

Used for dynamic locality dropdowns when a user selects a city.

### Query Parameters (Optional)
- `?city=Mumbai` — filter by city name
- `?city_id=1` — filter by city ID
- `?pincode=400050` — filter by postal pincode
- `?search=Bandra` — search locality name or pincode

### Response — 200 OK
```json
[
  {
    "id": 1,
    "city": 1,
    "city_name": "Mumbai",
    "city_state": "Maharashtra",
    "name": "Bandra West",
    "slug": "mumbai-bandra-west",
    "pincode": "400050",
    "is_active": true,
    "created_at": "2026-09-08T14:00:00+05:30",
    "updated_at": "2026-09-08T14:00:00+05:30"
  }
]
```

---

## 5. Add Locality under a City (Admin Only)

**POST** `/api/locations/localities/`

### Request Headers
```http
Authorization: Bearer <admin_token>
Content-Type: application/json
```

### Request Body
```json
{
  "city": 1,
  "name": "Khar West",
  "pincode": "400052",
  "is_active": true
}
```

### Response — 201 Created
```json
{
  "id": 3,
  "city": 1,
  "city_name": "Mumbai",
  "city_state": "Maharashtra",
  "name": "Khar West",
  "slug": "mumbai-khar-west",
  "pincode": "400052",
  "is_active": true,
  "created_at": "2026-09-08T14:10:00+05:30",
  "updated_at": "2026-09-08T14:10:00+05:30"
}
```

> **Note on Image Uploads & Formats:**
> - Supports `multipart/form-data` with cover image passed under `image`, `locality_image`, `cover_image`, or `file`.
> - City can be passed as `city`, `city_id`, `cityId`, or city name string.

---

## 6. Update Locality (Admin Only)

- **PATCH / PUT** `/api/locations/localities/{id}/`

Both `PATCH` and `PUT` are supported for compatibility with all frontend form libraries.

### Request Body (Multipart or JSON)
```json
{
  "pincode": "400053",
  "is_active": true,
  "image": "http://localhost:8000/media/localities/images/patia.jpg"
}
```
*Note: Passing an existing image URL string or empty string will preserve the existing image without DRF validation errors.*

### Response — 200 OK
```json
{
  "id": 3,
  "city": 1,
  "city_name": "Mumbai",
  "name": "Khar West",
  "pincode": "400053",
  "image_url": "http://localhost:8000/media/localities/images/khar.jpg",
  "is_active": true
}
```

---

## 7. Locality Cover Image Upload / Remove (Dedicated Endpoints)

- **POST** `/api/locations/localities/{id}/image/` (or `/upload-image/`)
- **DELETE** `/api/locations/localities/{id}/image/`

Dedicated endpoints for direct cover image upload / change actions.

### Headers (POST)
```http
Authorization: Bearer <admin_token>
Content-Type: multipart/form-data
```

### Form Fields (POST)
- `image` (or `locality_image`, `file`, `photo`): Binary image file (JPEG, PNG, WEBP, <= 10MB)

### Response — 200 OK
```json
{
  "message": "Locality cover image updated successfully.",
  "locality": {
    "id": 3,
    "city": 1,
    "name": "Khar West",
    "image_url": "http://localhost:8000/media/localities/images/khar_new.jpg"
  }
}
```

---

## 8. Delete City or Locality (Admin Only)

- **DELETE** `/api/locations/cities/{id}/`
- **DELETE** `/api/locations/localities/{id}/`

### Response — 200 OK
```json
{
  "message": "Locality deleted successfully."
}
```

---

## 9. Live Auto-Detect Location, City & Localities (Zero DB Dependency)

- **GET** `/api/location/auto-detect/` (or `/api/locations/auto-detect/`)
- **Access**: Public (Guest, Buyer, Owner, Agent, Admin)

Automatically determines the user's city via live reverse geocoding, dynamically discovers the constituent localities/neighbourhoods belonging to that city, and retrieves nearby famous landmark places (temples, tourist attractions, hospitals, colleges) with live photos and encyclopedic descriptions.

### Query Parameters
| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `lat` | float | Optional | Default city center (20.2961) | Decimal latitude from browser geolocation |
| `lon` | float | Optional | Default city center (85.8245) | Decimal longitude from browser geolocation |
| `radius` | int | Optional | `10` | Discovery radius in kilometers (max 100) |
| `category` | string | Optional | `all` | Filter: `all`, `worship`, `healthcare`, `education`, `attraction` |

### Response — 200 OK
```json
{
  "status": "success",
  "detected_location": {
    "city": "Bhubaneswar",
    "state": "Odisha",
    "locality": "Jayadev Vihar",
    "postcode": "751013",
    "latitude": 20.2961,
    "longitude": 85.8245,
    "formatted_address": "Nandankanan Road, Ward 12, Bhubaneswar, Odisha, 751013, India",
    "is_fallback": false
  },
  "city": "Bhubaneswar",
  "state": "Odisha",
  "total_localities": 18,
  "localities": [
    {
      "name": "Jayadev Vihar",
      "type": "neighbourhood",
      "latitude": 20.3015,
      "longitude": 85.8239,
      "distance_from_center_km": 0.0
    },
    {
      "name": "Patia",
      "type": "suburb",
      "latitude": 20.3588,
      "longitude": 85.8166,
      "distance_from_center_km": 6.98
    },
    {
      "name": "Nayapalli",
      "type": "neighbourhood",
      "latitude": 20.2964,
      "longitude": 85.8152,
      "distance_from_center_km": 0.97
    }
  ],
  "total_places": 12,
  "nearby_places": [
    {
      "id": "place_iit_bhubaneswar",
      "title": "IIT Bhubaneswar",
      "category_key": "education",
      "category_label": "Colleges & Universities",
      "category_badge_color": "purple",
      "distance_km": 0.77,
      "distance_label": "0.77 km away",
      "image_url": "https://images.unsplash.com/photo-1541339907198-e08756dedf3f?auto=format&fit=crop&w=900&q=80",
      "description": "Indian Institute of Technology Bhubaneswar is a public technical university established by the government of India in 2008...",
      "short_description": "Colleges & Universities",
      "address": "Bhubaneswar, Odisha",
      "latitude": 20.303,
      "longitude": 85.824,
      "directions_url": "https://www.google.com/maps/dir/?api=1&destination=20.303,85.824"
    },
    {
      "id": "place_pgimer_and_capital_hospital",
      "title": "PGIMER and Capital Hospital, Bhubaneswar",
      "category_key": "healthcare",
      "category_label": "Healthcare & Hospitals",
      "category_badge_color": "blue",
      "distance_km": 4.0,
      "distance_label": "4.0 km away",
      "image_url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/.../800px-Capital_Hospital.jpg",
      "description": "Post Graduate Institute of Medical Education and Research and Capital Hospital is a premier government hospital and medical college...",
      "short_description": "Healthcare & Hospitals",
      "address": "Bhubaneswar, Odisha",
      "latitude": 20.263,
      "longitude": 85.821,
      "directions_url": "https://www.google.com/maps/dir/?api=1&destination=20.263,85.821"
    }
  ]
}
```

---

## 10. Nearby Landmark Places by Category

- **GET** `/api/location/nearby-places/` (or `/api/locations/nearby-places/`)
- **Access**: Public

Focused endpoint to retrieve categorized place cards for locality or property detail pages.

### Query Parameters
| Parameter | Type | Required | Description |
|---|---|---|---|
| `lat` | float | Optional | Latitude (defaults to Bhubaneswar) |
| `lon` | float | Optional | Longitude (defaults to Bhubaneswar) |
| `city` | string | Optional | City name |
| `radius` | float | Optional | Radius in km (default `10.0`) |
| `category` | string | Optional | Category filter: `worship`, `healthcare`, `education`, `attraction`, `all` |

### Response — 200 OK
```json
{
  "status": "success",
  "city": "Bhubaneswar",
  "coordinates": {
    "latitude": 20.2961,
    "longitude": 85.8245
  },
  "radius_km": 10.0,
  "category": "healthcare",
  "total_places": 4,
  "places": [
    {
      "id": "place_pgimer_and_capital_hospital",
      "title": "PGIMER and Capital Hospital, Bhubaneswar",
      "category_key": "healthcare",
      "category_label": "Healthcare & Hospitals",
      "category_badge_color": "blue",
      "distance_km": 4.0,
      "distance_label": "4.0 km away",
      "image_url": "https://thumb.wikimedia.org/wikipedia/commons/thumb/...",
      "description": "Post Graduate Institute of Medical Education and Research and Capital Hospital...",
      "short_description": "Healthcare & Hospitals",
      "address": "Bhubaneswar, Odisha",
      "latitude": 20.263,
      "longitude": 85.821,
      "directions_url": "https://www.google.com/maps/dir/?api=1&destination=20.263,85.821"
    }
  ]
}
```

