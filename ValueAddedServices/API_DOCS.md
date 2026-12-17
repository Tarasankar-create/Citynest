# Value Added Services (VAS) API Documentation

The **`ValueAddedServices`** app powers the digital legal agreements, property valuation, legal advisory, municipal building plan approvals, home insurance directory, partner onboarding, and interiors cost estimation.

---

## 🚀 Base URL
`/api/vas/`

---

## 📑 Summary of Endpoints

| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/rent-agreements/` | Public / Guest | Submit 5-step digital e-stamped rent agreement |
| `GET` | `/rent-agreements/` | Authenticated | List user's rent agreements (Admin sees all) with status filter |
| `GET` | `/rent-agreements/<id>/` | Authenticated | Retrieve single rent agreement details |
| `PATCH` | `/rent-agreements/<id>/` | Authenticated / Admin | Update agreement status, payment status, or custom clauses |
| `DELETE` | `/rent-agreements/<id>/` | Authenticated | Delete rent agreement draft/request (Owner or Admin) |
| `GET` | `/insurance/` | Public | Compare home & property insurance policies (settlement ratios, premiums) |
| `GET` | `/insurance/<id>/` | Public | Retrieve single insurance policy details & coverage breakdown |
| `POST` | `/requests/` | Public / Guest | Submit request for Valuation, Legal, Plan Sanction, Insurance Quote, Partner For Sale |
| `GET` | `/requests/` | Authenticated | List service requests (User sees own, Admin sees all, filtered by `service_type`) |
| `GET` | `/requests/<id>/` | Authenticated | Retrieve request details |
| `PATCH` | `/requests/<id>/` | Admin, Agent | Update request status (*in_progress, report_generated, completed*), assign expert, add notes |
| `POST` | `/interiors-estimator/calculate/` | Public | Interactive cost estimator for interiors based on BHK, carpet area, city & quality tier |

---

## 1. Digital Rent Agreement (5-Step Workflow)

### `POST /api/vas/rent-agreements/`
**Body:**
```json
{
  "landlord_name": "Suresh Gupta",
  "landlord_mobile": "9811122233",
  "landlord_email": "suresh.gupta@example.com",
  "landlord_pan": "ABCDE1234F",
  "landlord_aadhar": "998877665544",
  "landlord_address": "House 12, Janpath, Bhubaneswar",
  "tenant_name": "Rohan Mehra",
  "tenant_mobile": "9876543210",
  "tenant_email": "rohan@example.com",
  "tenant_pan": "BCDEF2345G",
  "tenant_aadhar": "887766554433",
  "tenant_address": "Flat 402, Royal Palms, Patia",
  "property_address": "Flat 402, Royal Palms, Patia, Bhubaneswar",
  "city": "Bhubaneswar",
  "locality": "Patia",
  "pincode": "751024",
  "property_type": "2 BHK Apartment",
  "furnishing_status": "Fully Furnished",
  "monthly_rent": "22000.00",
  "security_deposit": "44000.00",
  "maintenance_charges": "2000.00",
  "agreement_duration_months": 11,
  "lockin_period_months": 6,
  "notice_period_months": 1,
  "agreement_start_date": "2026-10-01",
  "stamp_duty_amount": "500.00",
  "custom_clauses": [
    "No subletting allowed",
    "Electricity & Water bills paid by tenant"
  ]
}
```

**Response (`201 Created`):**
```json
{
  "message": "Rent agreement draft submitted successfully.",
  "data": {
    "id": 1,
    "agreement_id": "RNT0809260001",
    "landlord_name": "Suresh Gupta",
    "tenant_name": "Rohan Mehra",
    "monthly_rent": "22000.00",
    "status": "draft",
    "payment_status": "pending",
    "created_at": "2026-09-08T17:22:00.000000+05:30"
  }
}
```

### `DELETE /api/vas/rent-agreements/<id_or_agreement_id>/`
Delete a rent agreement request. Permitted for the initiating owner or Admin.

**Response (`200 OK`):**
```json
{
  "message": "Rent agreement deleted successfully.",
  "agreement_id": "RNT0809260001"
}
```

---

## 2. Generic Service Requests (Valuation, Legal, Plan Sanction, Partner, Property Listing)

### `POST /api/vas/requests/`

#### Example A: Property Listing Request (Sell or Rent)
Submit an assisted property listing request with CityNest to sell or rent out a property:
```json
{
  "service_type": "property_listing",
  "listing_type": "sell",
  "client_name": "Ramesh Chandra",
  "client_mobile": "9876543210",
  "client_email": "ramesh@example.com",
  "city": "Bhubaneswar",
  "property_type": "3 BHK Apartment",
  "property_size_sqft": "1650",
  "property_address": "Flat 402, Royal Residency, Patia",
  "expected_price": "8500000",
  "description": "Looking to sell our 3BHK flat urgently.",
  "bhk": "3 BHK",
  "furnishing": "Semi-Furnished"
}
```
*(Also supports direct `service_type: "sell"`, `service_type: "rent"`, or camelCase aliases `listingType: "sell"|"rent"` and `expectedPrice`).*

**Response (`201 Created`):**
```json
{
  "message": "Your Property Listing request has been submitted successfully.",
  "data": {
    "id": 12,
    "request_id": "VAS3009260001",
    "service_type": "PROPERTY_LISTING",
    "service_type_display": "Property Listing",
    "sub_service_type": "Sell",
    "client_name": "Ramesh Chandra",
    "client_mobile": "9876543210",
    "client_email": "ramesh@example.com",
    "city": "Bhubaneswar",
    "property_type": "3 BHK Apartment",
    "property_size_sqft": "1650",
    "property_address": "Flat 402, Royal Residency, Patia",
    "estimated_budget": "8500000.00",
    "description": "Looking to sell our 3BHK flat urgently.",
    "status": "new",
    "status_display": "New Request",
    "parameters": {
      "listing_type": "Sell",
      "bhk": "3 BHK",
      "furnishing": "Semi-Furnished",
      "expected_price": "8500000"
    }
  }
}
```

#### Example B: Property Valuation Request
```json
{
  "service_type": "PROPERTY_VALUATION",
  "sub_service_type": "Circle Rate & Market Estimate",
  "client_name": "Rohan Mehra",
  "client_mobile": "9876543210",
  "client_email": "rohan@example.com",
  "city": "Bhubaneswar",
  "property_type": "3 BHK Apartment",
  "property_size_sqft": "1650 sqft",
  "property_address": "88 Infocity Road, Patia",
  "description": "Need accurate valuation report for bank loan clearance and resale pricing."
}
```

**Response (`201 Created`):**
```json
{
  "message": "Your Property Valuation request has been submitted successfully.",
  "data": {
    "id": 1,
    "request_id": "VAS0809260001",
    "service_type": "PROPERTY_VALUATION",
    "service_type_display": "Property Valuation",
    "client_name": "Rohan Mehra",
    "status": "new",
    "status_display": "New Request"
  }
}
```

#### Filtering Requests by Service Type:
- `GET /api/vas/requests/?service_type=property_listing` — Lists all property listing requests (both Property Listing and SELL or RENT).
- `GET /api/vas/requests/?service_type=sell_or_rent` — Lists requests under the `SELL_OR_RENT` service type ("SELL or RENT").
- `GET /api/vas/requests/?service_type=sell` — Filters specifically to property sale requests (`sub_service_type="Sell"`).
- `GET /api/vas/requests/?service_type=rent` — Filters specifically to property rental requests (`sub_service_type="Rent"`).

#### Dedicated Endpoint:
- `POST /api/vas/property-listing/` (alias `/api/vas/property-listings/`) — Dedicated endpoint for property listing requests. Supports `service_type` `"PROPERTY_LISTING"` and `"SELL_OR_RENT"`.

---

## 3. Interiors Budget Estimator Calculator

### `POST /api/vas/interiors-estimator/calculate/`
**Body:**
```json
{
  "bhk_type": "3 BHK",
  "carpet_area_sqft": 1400,
  "city_type": "Tier-1",
  "quality_tier": "Premium",
  "rooms_selected": ["Living Room", "Master Bedroom", "Kids Bedroom", "Modular Kitchen", "Dining"]
}
```

**Response (`200 OK`):**
```json
{
  "parameters": {
    "bhk_type": "3 BHK",
    "carpet_area_sqft": 1400,
    "city_type": "Tier-1",
    "quality_tier": "Premium",
    "rooms_selected": ["Living Room", "Master Bedroom", "Kids Bedroom", "Modular Kitchen", "Dining"]
  },
  "rate_per_sqft": "1450.00",
  "total_estimated_budget": "2030000.00",
  "cost_breakdown": {
    "modular_woodwork_kitchen": "913500.00",
    "painting_civil_false_ceiling": "406000.00",
    "electrical_lighting_automation": "304500.00",
    "furnishing_loose_furniture": "406000.00"
  },
  "timeline_estimate": "45 - 60 Working Days"
}
```
