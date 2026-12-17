# 🏗️ CityNest — Builder App API Documentation

The **`Builder`** app provides complete developer lifecycle management, multi-tier project developments, nested unit configuration creation, bulk unit inventory management, Channel Partner Co-Broking, CRM project leads, and **Agent Project Mode** for **Developers, Builders, Channel Partner Agents, Buyers, and Admins**.

---

## 🚀 Base URL Paths
- `/api/builder/` — Core developer projects, inventory, leads, and co-broking routes
- `/api/builder-agent/projects/` — Dedicated **Builder Agent Project Mode** endpoint allowing licensed brokers to list whole developments
- `/api/agent/` — Dedicated **City Nest Field Agent Portal** for on-site physical inspections & owner OTP verification

---

## 📑 Summary of Endpoints

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder/projects/public/` | Public | Multi-facet project search & filter (city, type, price, status) |
| `GET` | `/api/builder/projects/public/<id_or_slug>/` | Public | Deep public view with unit configs, floor plans & developer profile |
| `GET` | `/api/builder/profiles/public/<id_or_user_id>/` | Public | Developer public branding portfolio with active projects |
| `GET` | `/api/builder/draft/` | Authenticated | Retrieve saved multi-step project draft |
| `POST` | `/api/builder/draft/` | Authenticated | Save or update in-progress project draft |
| `DELETE` | `/api/builder/draft/` | Authenticated | Clear project draft |
| `GET` | `/api/builder/check-subscription/` | Authenticated | Check builder plan quota and active listing limit |
| `GET` | `/api/builder/projects/` | Builder / Admin | List builder's projects (or all projects for Admin) |
| `POST` | `/api/builder/projects/` | Builder / Admin | Create new project with nested `builderUnits` array |
| `POST` | `/api/builder-agent/projects/` | Builder Agent / Admin | **Builder Agent Project Mode:** Post whole project under broker ownership |
| `GET` | `/api/builder/projects/<project_id>/` | Builder / Agent / Admin | Retrieve full project details for editing |
| `PATCH/PUT` | `/api/builder/projects/<project_id>/` | Creator / Admin | Update project specifications, pricing, amenities, or media |
| `DELETE` | `/api/builder/projects/<project_id>/` | Creator / Admin | Soft-delete / deactivate project |
| `DELETE` | `/api/builder/projects/media/<id>/` | Creator / Admin | Remove single media photo/video from project gallery |
| `GET` | `/api/builder/projects/<project_id>/units/` | Authenticated | List all unit configurations (1 BHK, 2 BHK, 3 BHK, etc.) |
| `POST` | `/api/builder/projects/<project_id>/units/` | Builder / Agent / Admin | Add single unit configuration with floor plan image |
| `PATCH/DELETE` | `/api/builder/projects/<project_id>/units/<config_id>/` | Creator / Admin | Update pricing/specs or delete single unit configuration |
| `GET` | `/api/builder/projects/<project_id>/inventory/` | Builder / Admin | List individual flat/unit inventory with tower & status filter |
| `POST` | `/api/builder/projects/<project_id>/inventory/` | Builder / Admin | Add single flat/unit to inventory |
| `PATCH/DELETE` | `/api/builder/projects/<project_id>/inventory/<unit_id>/` | Creator / Admin | Update unit status (`sold`, `booked`, `available`) or delete inventory unit |
| `POST` | `/api/builder/projects/<project_id>/inventory/bulk-upload/` | Builder / Admin | Bulk upload units via CSV file or JSON array |
| `GET` | `/api/builder/co-broking/` | Authenticated | List co-broking applications (User's or Admin all) |
| `POST` | `/api/builder/co-broking/` | Authenticated | Submit project for Channel Partner co-broking distribution |
| `GET` | `/api/builder/co-broking/<id>/` | Authenticated | View co-broking application details |
| `PATCH` | `/api/builder/co-broking/<id>/` | Admin Only | Update co-broking status (`approved`, `rejected`, `under_review`) |
| `DELETE` | `/api/builder/co-broking/<id>/` | Authenticated | Delete co-broking application (Initiator builder or Admin) |
| `POST` | `/api/builder/leads/` | Public / Guest | Submit customer enquiry/lead on a project |
| `GET` | `/api/builder/leads/` | Builder / Agent / Admin | List received leads with project & status filters |
| `PATCH` | `/api/builder/leads/<id>/` | Builder / Agent / Admin | Update lead status (`new`, `contacted`, `qualified`, `closed`) |
| `GET` | `/api/builder/dashboard/stats/` | Builder / Admin | KPI dashboard metrics (Active projects, Units, Leads conversion) |
| `GET/PUT` | `/api/builder/profile/my/` | Authenticated | Retrieve or update developer company profile & RERA license |
| `POST` | `/api/builder/projects/<project_id>/resubmit/` | Builder / Admin | Resubmit project after correcting requested revisions |
| `POST` | `/api/builder/projects/<project_id>/extend-approval/` | Builder / Admin | Self-service extension of approval validity window if plan was not activated |
| `GET` | `/api/builder/projects/<project_id>/payment-page/` | Builder / Admin | Dedicated payment checkout page (locked plan, `can_change_plan: false`, override discount) |
| `POST` | `/api/builder/projects/<project_id>/activate-plan/` | Builder / Admin | Post-approval plan activation using locked deal (₹0 quota reuse, ₹0 trial, or Razorpay order) |
| `POST` | `/api/builder/projects/<project_id>/verify-plan-payment/` | Builder / Admin | Verify Razorpay payment and publish project live |
| `GET` | `/api/builder/projects/<project_id>/edit-request/` | Builder / Admin | Retrieve project edit request status & single request quota eligibility |
| `POST` | `/api/builder/projects/<project_id>/edit-request/` | Builder / Admin | Submit proposed project edits for admin review with zero live platform downtime |
| `POST` | `/api/builder/projects/<project_id>/edit-request/cancel/` | Builder / Admin | Cancel a pending or needs-revision project edit request |
| `POST` | `/api/listings/admin/edit-requests/<change_id>/action/` | Admin Only | Admin action on edit request (`APPROVE`, `REJECT`, `REQUEST_REVISION`, `RESET_QUOTA`) |
| `POST` | `/api/builder/projects/<project_id>/renew/` | Builder / Admin | Renew expiring active project (₹0 quota reuse or Razorpay order) |
| `POST` | `/api/builder/projects/<project_id>/verify-renewal-payment/` | Builder / Admin | Verify renewal payment and extend expiration |
| `PATCH` | `/api/builder/admin/projects/<project_id>/status/` | Admin Only | Admin moderation review (`APPROVE`, `REQUEST_REVISION`, `REJECT`) & Plan/Price Override |

---

## 1. Single-Payload Project Creation

### `POST /api/builder/projects/`
Supports both modern **camelCase** and standard **snake_case** JSON payloads with 100% data fidelity:
* **Key Normalization**:
  * `builder_units` / `builderUnits`: automatically provisions child `ProjectUnitConfiguration` records with pure snake_case attributes (`unit_type`, `floor_number`, `carpet_area_min`, `carpet_area_max`, `built_up_area_min`, `built_up_area_max`, `price`, `price_per_sqft`, `sub_types`).
  * `sub_types`: array of subtype objects (`sub_type`, `carpet_area`, `built_up_area`, `plan_upload`, `plan_url`). Supports PDF layout documents (`.pdf`), images (`.png`, `.jpg`, `.webp`), pre-uploaded URLs, base64 strings, or direct multipart file attachments.
  * `project_area` / `projectArea` $\rightarrow$ saved to `total_land_area`.
  * `number_of_towers` / `numberOfTowers` $\rightarrow$ saved to `total_towers`.
  * **Zero-Verification Tag Policy**: In Builder projects, there is **NO individual listing verified tag** (`request_verified_tag` is permanently `false` and immutable). Field agent on-site inspections, verification fees, booking slots, and OTP verification are strictly reserved for individual owners. Developer credibility is governed at the company level:
    * **Developer Profile Verification (`BuilderProfile.is_verified`)**: Verified via `POST /api/auth/profile/request-verification/` using corporate PAN and `company_name` (or UIDAI Aadhaar e-KYC). Once authenticated, all developer projects inherit the verified developer trust status.
    * **RERA Authentication (`is_rera_approved`, `rera_badge`)**: Projects display official RERA registration details; verified RERA badges are awarded upon admin verification of the uploaded state RERA certificate.
    * **Automated Signals & Cascades**: If developer credentials are de-verified or suspended, signals instantly cascade de-verification to the developer profile and notify the developer via in-app and push channels.
* **Pure snake_case `specs_payload`**: All project and child unit specifications (`plot_size_min`, `plot_size_max`, `internal_road_width`, `approach_road_width`, `has_pent_house`, `pent_house_size`, `shed_height`, etc.) are stored **strictly in snake_case** without duplicate camelCase keys.

#### Headers
```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

#### Complete Payload Example:

```json
{
  "selectedUser": "builder",
  "listingMode": "project",
  "currentStep": 5,

  "projectName": "DLF Cyber Heights Luxury Towers",
  "developerName": "DLF Commercial Developers Ltd",
  "projectType": "Commercial",
  "projectSellType": "New Launch",
  "projectStatus": "Under Construction",
  "reraNumber": "RERA-OD-2026-9812",

  "city": "Bhubaneswar",
  "locality": "Patia",
  "subLocality": "Infocity Avenue",
  "landmark": "Opposite Silicon Tech Park",
  "pincode": "751024",
  "latitude": 20.3588,
  "longitude": 85.8194,

  "totalLandArea": "8.5 Acres",
  "totalTowers": 4,
  "totalUnits": 320,
  "availableUnits": 240,
  "launchDate": "2025-06-01",
  "possessionDate": "2028-12-31",

  "price": "7500000.00",
  "minPrice": "6500000.00",
  "maxPrice": "18500000.00",
  "priceUnit": "Lakh",
  "priceNegotiable": false,

  "amenities": [
    "Clubhouse",
    "High Speed Elevators",
    "24/7 Security",
    "Power Backup",
    "Multi-level Car Parking",
    "Central Air Conditioning"
  ],
  "customAmenities": [
    "Helipad",
    "EV Fast-Charging Stations"
  ],

  "videoUrl": "https://youtube.com/watch?v=dlf_project_tour",
  "requestVerifiedTag": true,

  "builder_units": [
    {
      "unit_type": ["2 BHK"],
      "floor_number": "3",
      "carpet_area_min": "900",
      "carpet_area_max": "1000",
      "built_up_area_min": "1200",
      "built_up_area_max": "1400",
      "price": 7500000.0,
      "price_per_sqft": "6250",
      "price_negotiable": false,
      "floor_plan_image": "https://storage.citynest.in/plans/dlf_2bhk.pdf",
      "sub_types": [
        {
          "sub_type": "Type A",
          "carpet_area": "900",
          "built_up_area": "1200",
          "plan_upload": "https://storage.citynest.in/plans/dlf_2bhk_type_a.pdf"
        },
        {
          "sub_type": "Type B",
          "carpet_area": "1000",
          "built_up_area": "1400",
          "plan_upload": "https://storage.citynest.in/plans/dlf_2bhk_type_b.pdf"
        }
      ]
    }
  ]
}
```

#### 🛡️ RERA Verification & "RERA Approved" Badge:
- **`reraNumber` / `rera_number`** (String, Optional): Project-specific RERA registration number.
- **`reraCertificate` / `rera_certificate`** (File, Optional): Scanned RERA certificate (PDF, JPG, PNG, WebP $\le$ 5MB).
- **`reraValidUntil` / `rera_valid_until`** (Date, Optional): Expiration / completion validity date of the RERA registration (`YYYY-MM-DD`). If expired, RERA approval badge is automatically revoked.
- **`rera_status` / `reraStatus`** (String, Read-Only): Lifecycle compliance status (`NOT_SUBMITTED`, `UNDER_REVIEW`, `APPROVED`, `EXPIRED`).
- **`rera_help_note`** (String, Advisory): Provides immediate frontend guidance if developer provides `rera_number` without uploading the supporting certificate.
- **Admin Moderation & Badge Allocation**:
  - **RERA Uploaded & Admin Approved**: When a builder uploads a RERA certificate and the admin approves it during the project moderation review stage, the project listing displays the verified **`"RERA Approved"`** badge:
    ```json
    {
      "is_rera_approved": true,
      "isReraApproved": true,
      "rera_badge": "RERA Approved",
      "reraBadge": "RERA Approved",
      "rera_status": "APPROVED",
      "tags": ["RERA Approved"],
      "rera_number": "RERA-OD-2026-9812",
      "reraNumber": "RERA-OD-2026-9812",
      "rera_certificate_url": "https://api.citynest.com/media/projects/rera_certificates/cert.pdf",
      "rera_valid_until": "2028-12-31"
    }
    ```
  - **RERA Not Uploaded**: If no RERA certificate was uploaded by the builder, simply nothing will show about RERA on public pages (`"is_rera_approved": false`, `"rera_badge": null`, `"rera_certificate_url": null`, `"rera_number": ""`, and no `"RERA Approved"` in tags).
  - **Late RERA Submission for Live Projects**:
    Developers can submit or update their RERA certificate & number at any time without project downtime via:
    `POST /api/builder/projects/<project_id>/submit-rera/` (multipart form-data: `rera_certificate`, optional `rera_number`, optional `rera_valid_until`). It queues the certificate for admin review (`rera_status: "UNDER_REVIEW"`) while keeping the project live.

#### Public Filter:
- `GET /api/builder/projects/public/?rera_approved=true` — Filters and returns only projects carrying the verified **"RERA Approved"** badge.
- `GET /api/builder/projects/public/?launch_date=YYYY-MM-DD` (or `lunch_date=`) — Filter projects by exact launch date.
- `GET /api/builder/projects/public/?launch_year=YYYY` (or `lunch_year=`) — Filter projects by launch year.

#### Launch Date / Lunch Date Optional Field:
- **Field Name**: `launch_date` (Accepts alias: `lunch_date`)
- **Type**: `String (YYYY-MM-DD)` or `null`, optional.
- **Listing & Detail Output**: Returns `launch_date` and `lunch_date` (snake_case) in all public and builder project listing/detail endpoints.

---

## 2. 🤝 Builder Agent Project Mode

### `POST /api/builder-agent/projects/`
Enables licensed **Builder Agents & Commercial Brokers** to list full developer projects (not just individual flats) directly on the platform:
- The authenticated agent is recorded as the project creator/broker (`project.builder = request.user`).
- Supports the exact same rich specification and `builderUnits` payload as `/api/builder/projects/`.
- Enables agents to capture leads, earn developer co-broking commission splits, and manage inventory directly.

---

## 3. Multi-Step Project Drafts

### `GET /api/builder/draft/`
Retrieves the logged-in builder or agent's draft project.

### `POST /api/builder/draft/`
Persists draft data across project creation steps 1–5:
```json
{
  "step": 2,
  "draft_data": {
    "projectName": "Skyline Serenity",
    "developerName": "Skyline Builders",
    "projectType": "Residential",
    "city": "Bhubaneswar",
    "locality": "Khandagiri",
    "totalUnits": 120
  }
}
```

### `DELETE /api/builder/draft/`
Clears saved project draft.

---

## 4. Bulk Inventory Upload (Flats / Towers)

### `POST /api/builder/projects/<project_id>/inventory/bulk-upload/`
Bulk upload individual apartments/units into project inventory via JSON or CSV file:

**JSON Format:**
```json
{
  "units": [
    {
      "tower": "Tower A",
      "floor_number": "1",
      "unit_number": "101",
      "bhk_type": "2 BHK",
      "carpet_area": "920 sqft",
      "price": "5500000.00",
      "facing_direction": "East",
      "status": "available"
    },
    {
      "tower": "Tower A",
      "floor_number": "1",
      "unit_number": "102",
      "bhk_type": "3 BHK",
      "carpet_area": "1340 sqft",
      "price": "8500000.00",
      "facing_direction": "North",
      "status": "available"
    }
  ]
}
```

**CSV Format:**
Upload `.csv` file with headers: `tower,floor_number,unit_number,bhk_type,super_builtup_area,carpet_area,price,facing_direction,status`.

---

## 5. Channel Partner Co-Broking

### `POST /api/builder/co-broking/`
Submit an enterprise co-broking partnership request:
```json
{
  "company_name": "Skyline Developers Pvt Ltd",
  "contact_person": "Vikram Sethi",
  "contact_mobile": "9876543210",
  "contact_email": "vikram@skyline.com",
  "pan_number": "AAACS1234K",
  "project_name": "Skyline Serenity Phase 2",
  "project_type": "Residential",
  "city": "Bhubaneswar",
  "commission_split_percentage": "2.50",
  "marketing_support_needed": "Dedicated digital campaigns and channel partner distribution."
}
```

### `DELETE /api/builder/co-broking/<id>/`
Delete a submitted co-broking application. Permitted for the initiating builder or Admin.

**Response (`200 OK`):**
```json
{
  "message": "Co-broking application deleted successfully.",
  "id": 14
}
```

---

## 6. Leads CRM, Contact Actions, & Developer Enquiries

### 6.1 Direct Contact Actions ("Call Now" & "WhatsApp")
- `POST /api/builder/call-now/`
- `POST /api/builder/whatsapp/`
- `POST /api/builder/contact/action/`
- `GET /api/builder/projects/<project_id_or_slug>/call/`
- `GET /api/builder/projects/<project_id_or_slug>/whatsapp/`

Directly retrieves contact phone and deep WhatsApp URL, while logging an interaction lead.

#### Headers & Payload:
```json
{
  "project_id": "PRJ2109260026",
  "name": "Amit Patel",
  "phone": "9876543210"
}
```

#### Response — 200 OK:
```json
{
  "action": "call",
  "project_id": "PRJ2109260026",
  "project_name": "DLF Cyber Heights Luxury Towers",
  "builder_name": "DLF Commercial Developers Ltd",
  "contact_mobile": "9876543210",
  "whatsapp_number": "9876543210",
  "whatsapp_url": "https://wa.me/919876543210?text=...",
  "call_url": "tel:9876543210",
  "lead_recorded": true,
  "lead_id": 42
}
```

> [!IMPORTANT]
> **Strict Validation & No Random Fallbacks**:
> - If `project_id` is invalid or nonexistent, returns `404 Not Found` (`{"detail": "Project not found."}`).
> - If project is unapproved or inactive, returns `400 Bad Request` (`{"detail": "Project contact is not available as this project is inactive or pending approval."}`).
> - Recorded `BuilderLead` records automatically sync `builder = project.builder`.

---

### 6.2 Submit Customer Enquiry on Project or Developer Profile

#### `POST /api/builder/leads/`

Allows buyers to submit an enquiry for a specific project OR directly for a developer's company profile.

**A) Project Enquiry Payload:**
```json
{
  "project_id": "PRJ2109260026",
  "name": "Rajesh Sharma",
  "mobile": "9988776655",
  "email": "rajesh@example.com",
  "preferred_bhk": "3 BHK",
  "message": "Interested in site visit this weekend."
}
```

**B) Direct Developer Profile Enquiry Payload (Without Project):**
```json
{
  "builder_id": "BL202610001",
  "name": "Rajesh Sharma",
  "mobile": "9988776655",
  "message": "Interested in developer portfolio and upcoming launches."
}
```

#### Response — 201 Created:
```json
{
  "message": "Enquiry submitted successfully to the developer team.",
  "data": {
    "id": 43,
    "project": 12,
    "project_id": "PRJ2109260026",
    "project_name": "DLF Cyber Heights Luxury Towers",
    "builder": 5,
    "builder_name": "DLF Commercial Developers Ltd",
    "name": "Rajesh Sharma",
    "mobile": "9988776655",
    "email": "rajesh@example.com",
    "status": "new",
    "created_at": "2026-10-09T17:00:00+05:30"
  }
}
```

> [!NOTE]
> **CRM Lead Preservation**:
> Inquiries are preserved under the developer's CRM even if a project is later deleted (`on_delete=models.SET_NULL`). Both project and profile leads appear seamlessly in `GET /api/builder/leads/` and `GET /api/builder/dashboard/stats/`.

---

## 7. Project Reactivation Quota Enforcement

### `PATCH /api/builder/projects/<project_id>/`

**Approved Project Direct Modification Guard:**
- Once a project is approved (`moderation_status == "approved"`), direct `PATCH` of all fields (including `price`, `description`, `project_name`, `total_units`, etc.) is **strictly locked** for non-admin users.
- Only the `is_active` boolean toggle (`is_active: true/false`) is permitted directly.
- Any attempt to modify fields directly returns `400 Bad Request`:
  ```json
  {
    "detail": "Approved projects cannot be modified directly. Please submit an edit request via POST /api/builder/projects/<project_id>/edit-request/ to propose changes.",
    "code": "EDIT_REQUEST_REQUIRED",
    "disallowed_fields": ["price", "description"],
    "edit_request_url": "/api/builder/projects/PRJ12345/edit-request/"
  }
  ```
- All proposed changes must be submitted through **Approach B: Zero-Downtime Edit Requests** (`POST /api/builder/projects/<project_id>/edit-request/`).

**Reactivating a Deactivated Project (`"is_active": true`):**
1. Verifies that `moderation_status == "approved"`.
2. Validates against the builder's active subscription `max_listings` quota.
3. If the quota is already exhausted by other active projects, returns `402 Payment Required`:
   ```json
   {
     "detail": "Cannot reactivate project: your plan's maximum active project quota (1) is reached. Please upgrade to reactivate.",
     "code": "QUOTA_EXHAUSTED"
   }
   ```

---

## 8. Builder Project Lifecycle, Moderation, Plan Locking & Edit Requests

The builder project lifecycle mirrors CityNest's post-approval listing model while enforcing tailored business rules:
1. **Upfront Plan Selection & Zero Payment Block**: Builders select their subscription plan upfront when submitting a project (`selected_plan_id` / `selectedPlanId`). Projects enter `pending` moderation review with the selected plan **locked** (`is_locked: false` while pending review).
2. **Strict Zero-Verification Tag Policy**: In Builder projects, there is **NO individual listing verified tag** (`request_verified_tag` is permanently `false` and non-editable).
   - No physical on-site inspections.
   - No verification fees (₹999 / ₹0).
   - No slot bookings or inspection calendars.
   - Builder credibility is established at company level via developer verification and state RERA registration (`is_rera_approved`, `rera_badge`).
3. **Admin Moderation & Custom Plan / Price Override**:
   - Admin takes moderation action (`APPROVE`, `REQUEST_REVISION`, `REJECT`).
   - **Plan / Price Override**: Admins can award custom discounts or apply special tailored developer plans:
     - `override_price`: Custom payable price (e.g., ₹1,999 instead of ₹5,000).
     - `override_plan_id`: Targeted subscription plan.
     - `override_reason`: Reason for discount or override (e.g., "Special partner inaugural pricing").
   - If the effective price is ₹0 or the builder has active quota remaining, the project is auto-activated upon approval.
   - Otherwise, the project transitions to `moderation_status: "approved"`, `requires_payment: true`, `payment_status: "pending"` (`action_section.type == "MAKE_PAYMENT"`).
4. **Locked Payment Page (`GET /api/builder/projects/<project_id>/payment-page/`)**:
   - Displays project summary, locked plan, and `can_change_plan: false` (strictly enforced; plan cannot be modified).
   - If an admin override exists, original plan is struck through, and payable plan displays override price and calculated savings.
   - Includes approval validity timers and expiry countdown.
5. **Locked Plan Activation & Razorpay Checkout**:
   - `POST /api/builder/projects/<project_id>/activate-plan/` auto-resolves the locked plan/override without needing `plan_id` in request body.
   - Generates a Razorpay order matching the effective locked amount.
   - `POST /api/builder/projects/<project_id>/verify-plan-payment/` validates the signature, records a `PaymentTransaction`, and marks the project live (`is_active: true`, `payment_status: "paid"`).
6. **Approach B Zero-Downtime Post-Live Edit Requests**:
   - Once a project is live, direct edits to identity and specifications are staged via `ListingEditRequest` (`target_type: "BUILDER_PROJECT"`).
   - The live project remains online with **100% zero platform downtime** while proposed changes are reviewed by admin.
   - **One Edit Request Rule**: Builders can only have one active/finalized edit request per project. If an edit request was finalized (approved/rejected), quota must be reset by admin (`RESET_QUOTA`) before submitting a new one.

---

### 8.1 The `action_section` Schema Contract

Every project response (`GET /api/builder/projects/` and `GET /api/builder/projects/<project_id>/`) includes a computed `action_section` dictionary that drives frontend banners, CTA buttons, and edit lockdowns:

```typescript
interface BuilderProjectActionSection {
  type: "PENDING_APPROVAL" | "REVISION_REQUESTED" | "REJECTED" | "MAKE_PAYMENT" | "CHOOSE_PLAN" | "PUBLISHED" | "EXPIRED_APPROVAL";
  title: string;
  message: string;
  status: "pending" | "approved" | "needs_revision" | "rejected";
  badge_color: "warning" | "error" | "info" | "success" | "neutral";
  can_edit: boolean;
  is_locked: boolean;
  can_activate_plan: boolean;
  can_change_plan: boolean; // Strictly false once submitted
  payment_page_url?: string;
  is_plan_overridden?: boolean;
  override_price?: number | null;
  override_reason?: string | null;
  can_renew: boolean;
  days_remaining: number | null;
  expires_at: string | null;
  admin_message?: string;
  admin_feedback?: Record<string, string>;
  rejection_reason?: string;
  is_resubmitted?: boolean;
  active_subscription_quota?: {
    has_quota: boolean;
    plan_name: string;
    remaining_slots: number;
    expires_at: string | null;
  };
}
```

---

### 8.2 Resubmit Project After Revision

#### `POST /api/builder/projects/<project_id>/resubmit/`

Call this endpoint after the builder has modified fields requested by the admin.

**Headers:**
```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

**Payload (Optional):**
```json
{
  "builder_note": "Updated tower completion dates and uploaded revised RERA certificate."
}
```

**Response — 200 OK:**
```json
{
  "status": "resubmitted",
  "message": "Project resubmitted successfully for admin review.",
  "project_id": "PRJ2109260026",
  "moderation_status": "pending",
  "action_section": {
    "type": "PENDING_APPROVAL",
    "title": "Pending Verification (Resubmitted)",
    "message": "Your project updates have been resubmitted and are currently under review by the CityNest moderation team.",
    "status": "pending",
    "badge_color": "warning",
    "can_edit": true,
    "is_locked": false,
    "is_resubmitted": true
  }
}
```

---

### 8.3 Dedicated Payment Page

#### `GET /api/builder/projects/<project_id>/payment-page/`

Presents the locked checkout details for an approved builder project.

**Response — 200 OK (With Admin Deal Override):**
```json
{
  "project_id": "PRJ2109260026",
  "project_name": "Mega Crown Towers",
  "slug": "mega-crown-towers",
  "moderation_status": "approved",
  "payment_status": "pending",
  "is_active": false,
  "already_paid": false,
  "requires_payment": true,
  "can_change_plan": false,
  "approval_validity_days": 14,
  "approval_expires_at": "2026-12-08T14:30:00Z",
  "remaining_approval_seconds": 1209500,
  "remaining_approval_hours": 335.9,
  "is_plan_overridden": true,
  "has_override": true,
  "override_reason": "Special inaugural discount for new developer",
  "original_plan": {
    "id": 2,
    "name": "Builder Gold Suite",
    "price": 5000.0,
    "duration_days": 60,
    "features": ["5 Listings", "Featured Badge"],
    "plan_type": "BUILDER_PLAN",
    "is_crossed_out": true
  },
  "payable_plan": {
    "id": 2,
    "name": "Builder Gold Suite",
    "price": 1999.0,
    "duration_days": 60,
    "features": ["5 Listings", "Featured Badge"],
    "plan_type": "BUILDER_PLAN",
    "is_override": true,
    "is_crossed_out": false
  },
  "amount_due": 1999.0,
  "discount_amount": 3001.0,
  "discount_percentage": 60.0,
  "has_quota": false,
  "can_use_quota": false,
  "activate_plan_url": "/api/builder/projects/PRJ2109260026/activate-plan/",
  "cover_image": "https://cdn.citynest.com/media/projects/cover.jpg"
}
```

---

### 8.4 Post-Approval Plan Activation

#### `POST /api/builder/projects/<project_id>/activate-plan/`

Activates the project using active quota or generates a Razorpay payment order for the locked plan/override price.

**Case A: Using Existing Subscription Quota (₹0)**
```json
{
  "use_quota": true
}
```

**Case B: Paid Activation (Auto-Resolves Locked Plan & Override Price)**
```json
{}
```

**Response — 200 OK (Payment Required):**
```json
{
  "status": "payment_required",
  "razorpay_order_id": "order_mock_proj_PRJ2109260026_1763972400",
  "order_id": "order_mock_proj_PRJ2109260026_1763972400",
  "amount": 1999.0,
  "amount_paise": 199900,
  "currency": "INR",
  "razorpay_key_id": "rzp_test_CityNest",
  "is_plan_overridden": true,
  "plan": {
    "id": 2,
    "name": "Builder Gold Suite",
    "price": 1999.0,
    "duration_days": 60
  },
  "project_id": "PRJ2109260026",
  "verify_url": "/api/builder/projects/PRJ2109260026/verify-plan-payment/"
}
```

---

### 8.5 Verify Plan Payment and Publish

#### `POST /api/builder/projects/<project_id>/verify-plan-payment/`

Verifies the Razorpay HMAC signature, provisions the `UserSubscription`, records a `PaymentTransaction`, and activates the project.

**Payload:**
```json
{
  "razorpay_order_id": "order_mock_proj_PRJ2109260026_1763972400",
  "razorpay_payment_id": "pay_Oabc123XYZ",
  "razorpay_signature": "e5c4d0...signature"
}
```

**Response — 200 OK:**
```json
{
  "status": "published",
  "message": "Payment verified successfully. Project is now live on marketplace!",
  "project_id": "PRJ2109260026",
  "is_active": true,
  "expires_at": "2027-01-23T23:59:59.999999+05:30",
  "payment_status": "paid"
}
```

---

### 8.6 Approach B Zero-Downtime Edit Request Workflow

Live approved builder projects remain 100% active on the platform while proposed modifications are reviewed by the moderation team.

#### 1. Check Edit Request Eligibility
`GET /api/builder/projects/<project_id>/edit-request/`

**Response — 200 OK:**
```json
{
  "has_active_request": false,
  "can_submit_edit_request": true,
  "has_used_edit_request": false,
  "reason": null,
  "edit_request": null
}
```

#### 2. Submit Proposed Edits
`POST /api/builder/projects/<project_id>/edit-request/`

**Payload:**
```json
{
  "proposed_changes": {
    "project_name": "Mega Crown Towers Phase 1",
    "price": "6500000.00",
    "description": "Updated project description with latest luxury finishes."
  },
  "owner_notes": "Added smart home specifications and adjusted initial pricing.",
  "proposed_photos": [
    "https://cdn.citynest.com/projects/staging/elevation_v2.jpg"
  ]
}
```

**Response — 201 Created:**
```json
{
  "success": true,
  "message": "Proposed changes submitted for admin review. Your builder project remains live on the platform with zero downtime.",
  "edit_request": {
    "change_id": "PRJ-EDT-2026-4321",
    "target_type": "BUILDER_PROJECT",
    "projectId": "PRJ2109260026",
    "targetTitle": "Mega Crown Towers",
    "status": "pending",
    "proposed_changes": {
      "project_name": "Mega Crown Towers Phase 1",
      "price": "6500000.00",
      "description": "Updated project description with latest luxury finishes."
    },
    "owner_notes": "Added smart home specifications and adjusted initial pricing."
  }
}
```

#### 3. Cancel Edit Request
`POST /api/builder/projects/<project_id>/edit-request/cancel/`

**Response — 200 OK:**
```json
{
  "success": true,
  "message": "Edit request has been cancelled successfully."
}
```

#### 4. Admin Edit Request Action
`POST /api/listings/admin/edit-requests/<change_id>/action/`

**Payload Actions:**
- `"APPROVE"`: Merges whitelisted proposed changes directly into the live `BuilderProject` and attaches proposed photos. Live record stays active.
- `"REJECT"`: Rejects proposed changes with reason. Original live project remains untouched.
- `"REQUEST_REVISION"`: Requests modifications on the proposed changes.
- `"RESET_QUOTA"`: Resets the builder's single edit request limit, enabling a new edit submission.

```json
{
  "action": "APPROVE",
  "reason": "Verified against state municipal master plan approval."
}
```

---

### 8.5 Project Renewal

#### `POST /api/builder/projects/<project_id>/renew/`

Renews an expiring or expired active project (within 7 days of expiry or after expiry). Reuses active subscription quota if available, or generates a Razorpay renewal order with price change transparency.

**Response (Quota Reuse) — 200 OK:**
```json
{
  "status": "renewed",
  "message": "Project renewed successfully using your active subscription quota!",
  "project_id": "PRJ2109260026",
  "expires_at": "2026-12-12T23:59:59.999999+05:30",
  "is_active": true,
  "used_quota": true
}
```

**Response (Paid Order with Price Change Transparency) — 200 OK:**
```json
{
  "status": "payment_required",
  "razorpay_order_id": "order_proj_rnw_12345",
  "amount": 6500.0,
  "amount_paise": 650000,
  "previous_amount": 5000.0,
  "price_changed": true,
  "is_dynamic_unit_price": false,
  "resolved_from_pack": false,
  "currency": "INR",
  "razorpay_key": "rzp_test_...",
  "project_id": "PRJ2109260026",
  "plan_id": 14,
  "plan_name": "Developer Master Tier",
  "renewal_days": 30,
  "verify_url": "/api/builder/projects/PRJ2109260026/verify-renewal-payment/"
}
```

* **Dynamic Single Renewal Resolution (Solution 1)**:
  - If the project was originally published under a multi-listing pack (`max_listings > 1`), direct renewal automatically resolves to a single renewal plan (`max_listings=1`) matching the builder's role (`resolved_from_pack: true`), or dynamically prorates per-unit rate (`is_dynamic_unit_price: true`) if enabled, rather than overcharging the entire multi-project package fee.
* **Override Plans Have No Renewal Rule**:
  - Custom override/discount plans granted during admin moderation are **one-time launch deals** and **cannot be renewed**.
  - Renewals must be performed under standard active catalog plans or active subscription quota.
  - Attempting to renew using a custom override plan (`is_custom=True` or `target_user_id`) returns `400 Bad Request`: `"Custom override plans cannot be renewed. Please select a standard subscription plan to renew."`.
  - When renewed via standard plans or quota, all override state (`is_plan_overridden = False`, `override_plan = None`, `override_price = None`, `override_reason = ""`) is automatically cleared.
* **Dynamic Project Quota Weight (Solution 2)**:
  - In pooled quotas, master projects consume dynamic slots configured via `ListingLifecycleConfig.project_quota_weight` (or plan features):
    $$\text{total\_used} = (\text{used\_projects} \times \text{project\_weight}) + \text{used\_listings} + \text{used\_renewals}$$
  - Project quota availability scales as $\text{project\_slots\_remaining} = \text{raw\_remaining} \mathbin{//} \text{project\_weight}$.
  - When renewed using quota, `active_sub.used_renewal_slots` increments by `project_quota_weight`.
* **Price Change Transparency**: If admin modified plan fees since original activation, `amount` reflects current plan price, `previous_amount` reflects past price, and `price_changed: true` alerts the builder. This information is also present in `_extract_project_lifecycle_metadata` via `ret["renewal_info"]` and `ret["action"]["renewal_info"]`.

#### `POST /api/builder/projects/<project_id>/verify-renewal-payment/`

Verifies Razorpay payment signature, extends `expires_at` cumulatively/non-destructively, issues a GST invoice, and updates transaction ledger.

**Request Body:**
```json
{
  "razorpay_order_id": "order_proj_rnw_12345",
  "razorpay_payment_id": "pay_proj_rnw_67890",
  "razorpay_signature": "signature_hash...",
  "plan_id": 14
}
```

**Response — 200 OK:**
```json
{
  "status": "renewed",
  "message": "Project renewed successfully.",
  "project_id": "PRJ2109260026",
  "expires_at": "2026-12-12T23:59:59.999999+05:30",
  "is_active": true,
  "renewal_days": 30,
  "invoice_number": "INV-202610-0089",
  "transaction_id": "TXN_78492019"
}
```

---

### 8.6 48-Hour Public Grace Period for Projects

#### `GET /api/builder/projects/public/<slug_or_id>/`

* When a project reaches expiry (`expires_at < now`), it is immediately unlisted from general directory search results (`is_active=False`).
* **Direct Links & SEO Preservation (48-Hour Grace Period)**:
  * For the first **48 hours after expiry**, direct page URLs continue returning **`HTTP 200 OK`** instead of `404 Not Found`.
  * Inquiries and buyer leads are paused:
  ```json
  {
    "project_id": "PRJ2109260026",
    "project_name": "Patia Green Heights",
    "is_active": false,
    "in_grace_period": true,
    "inquiries_closed": true,
    "can_enquire": false,
    "grace_period_notice": "This project recently expired and is currently under renewal. Inquiries are temporarily paused."
  }
  ```
  * Beyond 48 hours, direct links return **`HTTP 404 NOT FOUND`**.

---

### 8.6 Admin Moderation Review

#### `PATCH /api/builder/admin/projects/<project_id>/status/`

Admin endpoint to transition project moderation state.

**Access:** Admin only (`is_staff`, `is_superuser`, or `role == "ADMIN"`).

**Case A: Request Revisions**
```json
{
  "status": "needs_revision",
  "admin_message": "Please correct the RERA certificate and update tower launch dates.",
  "admin_feedback": {
    "rera_certificate": "Uploaded document is expired or blurry.",
    "launch_date": "Launch date cannot be in the past without completion certificate."
  }
}
```

**Case B: Approve Project**
```json
{
  "status": "approved",
  "admin_message": "Project verified and approved."
}
```

**Case C: Reject Project**
```json
{
  "status": "rejected",
  "rejection_reason": "Developer credentials could not be verified against RERA portal."
}
```

**Case D: Approve with Plan / Price Override**
```json
{
  "action": "PLAN_OVERRIDE",
  "override_plan_name": "Mega Buildcon Exclusive Launch Offer",
  "override_price": "1999.00",
  "override_duration_days": 60,
  "override_reason": "Special inaugural partner pricing"
}
```
* Or assign pre-created plan / direct price discount:
```json
{
  "action": "PLAN_OVERRIDE",
  "override_plan_id": 12,
  "override_price": "1499.00",
  "override_reason": "Pre-negotiated corporate developer rate"
}
```
*(Note: Cannot override already paid or quota-activated projects)*

**Case E: Remove Override (Revert to Original Selected Plan)**
```json
{
  "action": "REMOVE_OVERRIDE"
}
```
*(Or send `"remove_override": true` in payload. Restores the project's original standard plan pricing).*

**Response — 200 OK:**
```json
{
  "status": "success",
  "message": "Project status updated to needs_revision.",
  "project": {
    "project_id": "PRJ2109260026",
    "project_name": "DLF Cyber Heights Luxury Towers",
    "moderation_status": "needs_revision",
    "admin_message": "Please correct the RERA certificate and update tower launch dates.",
    "admin_feedback": {
      "rera_certificate": "Uploaded document is expired or blurry.",
      "launch_date": "Launch date cannot be in the past without completion certificate."
    },
    "is_active": false,
    "action_section": {
      "type": "REVISION_REQUESTED",
      "can_edit": true,
      "is_locked": false
    }
  }
}
```

---

### 8.7 Granular Unit Configuration & Flat Inventory Management

Builders can manage individual unit configurations and mark flats as `sold` in real-time without modifying parent project identity:

#### A) Unit Configuration Detail: `PATCH / DELETE /api/builder/projects/<project_id>/units/<config_id>/`
- **PATCH**: Update starting price, area, or available units count for a single configuration (e.g. 3 BHK Luxury).
- **DELETE**: Remove an incorrect unit configuration.

**Payload Example:**
```json
{
  "starting_price": "8500000.00",
  "units_available": 12
}
```

#### B) Flat Inventory Detail: `PATCH / DELETE /api/builder/projects/<project_id>/inventory/<unit_id>/`
- **PATCH**: Mark an individual flat as `sold`, `booked`, or `blocked`, and record buyer contact notes.
- **DELETE**: Remove an individual flat entry.

**Payload Example:**
```json
{
  "status": "sold",
  "buyer_name": "Rohan Jena",
  "buyer_contact": "9876543210",
  "notes": "Token advance received."
}
```

---

### 8.8 Self-Service Approval Validity Extension

#### `POST /api/builder/projects/<project_id>/extend-approval/`

If an approved project's 14-day validity window expires before the builder selects a subscription plan (`action_section.type == "EXPIRED_APPROVAL"`), the builder can call this endpoint to refresh the validity window.

**Response — 200 OK:**
```json
{
  "status": "success",
  "message": "Approval validity extended successfully. You can now choose a plan to publish your project.",
  "project_id": "PRJ2109260026",
  "approved_at": "2026-10-13T11:15:00+05:30",
  "can_activate_plan": true
}
```

---

### 8.9 Buyer Marketplace Search Filter Alignment

On the public project search endpoint (`GET /api/builder/projects/public/`):
- When buyers filter by `?is_verified=true`, `?isVerified=true`, or `?verified=true`, the endpoint automatically includes **RERA-approved builder projects** (`is_rera_approved=True`).
- This ensures developer projects are never hidden from buyers who filter for trusted/verified properties.

---

### 8.10 Developer Channel Partner Unit Requests & Direct Publishing

When licensed Builder Agents or Agents tag an existing active and approved Builder Project (`builder_project`), their unit listings are submitted directly to the developer for authorization:

| Method | Endpoint | Access / Role | Description |
|---|---|---|---|
| `GET` | `/api/builder/agent-requests/` | Developer / Builder | List all incoming agent unit listing authorization requests (`?status=pending,approved,rejected,expired` filter supported) |
| `GET` | `/api/builder/agent-requests/<listing_id>/` | Developer / Builder | Detailed view of an agent's unit authorization request |
| `POST` | `/api/builder/agent-requests/<listing_id>/approve/` | Developer / Builder | **Approve & Directly Publish**: Skips Admin review and agent subscription payment; directly marks `moderation_status='approved'`, `is_active=True`, and publishes the unit live |
| `POST` | `/api/builder/agent-requests/<listing_id>/reject/` | Developer / Builder | Reject authorization request with remarks (`rejection_reason`), setting listing inactive |

#### Approval Direct Publishing Mechanics:
1. **Master Project Safeguard**: Verifies that the referenced `BuilderProject` is currently active and approved.
2. **Direct Publishing**: Sets `builder_approval_status='approved'`, `moderation_status='approved'`, `is_active=True`, and `approved_at=now`.
3. **No Subscription Needed**: Sets `requires_payment=False`, `payment_status='not_required'`, and `user_subscription=None`. The unit is covered under the master project's existing subscription.
4. **Expiry Alignment**: Inherits `expires_at` from the developer project.
5. **Real-Time Notification**: Dispatches In-App and push notifications to the submitting agent confirming live publication.




### Extended Project Management & Inquiries
- `POST /api/builder/projects/<project_id>/reapply-approval/`: Re-apply for moderation approval if approval window elapsed before subscription activation.
- `POST /api/builder/projects/<identifier>/contact-owner/`: Direct inquiry to project builder sales desk.
- `GET /api/builder/top-builders/`: Public directory of verified premier builders ranked by active projects.


---

## 9. Builder Advertise With Us & Guaranteed Calendar Slot Booking

Real estate developers can book guaranteed calendar slots for high-impact promotional banners across the Buyer Home Page and Search interfaces.

### Endpoints Overview

| Method | Endpoint | Role / Access | Description |
|---|---|---|---|
| `GET` | `/api/builder/advertise/plans/` | Public / Builder | View active advertising packages (`POST_PLAN`) |
| `GET` | `/api/builder/advertise/calendar-availability/` | Public / Builder | Check daily banner slot vacancies, active holds & continuous availability |
| `POST` | `/api/advertise/checkout-hold/` | Authenticated Builder | Temporarily lock dates for 15 minutes before checkout |
| `POST` | `/api/builder/advertise/` | Builder / Admin | Submit developer advertising request (supports linking an approved `projectId`) |
| `GET` | `/api/builder/advertise/<id>/` | Builder / Admin | Retrieve individual ad request details, metrics & active edit status |
| `POST` | `/api/builder/advertise/<id>/media/` | Builder / Admin | Upload creative banner images and high-resolution assets |
| `GET` | `/api/builder/advertise/<id>/payment-page/` | Builder / Admin | Post-approval checkout page with 48-hour countdown timer |
| `POST` | `/api/builder/advertise/<id>/select-plan/` | Builder | Select plan, lock dates, acquire 15-min hold, create Razorpay order |
| `POST` | `/api/builder/advertise/<id>/verify-payment/` | Builder / Admin | Verify Razorpay payment, auto-schedule or activate banner ad |
| `POST` | `/api/builder/advertise/<id>/resubmit/` | Builder | Resubmit ad after admin revision (resets lapsed dates) |
| `POST` | `/api/builder/advertise/<id>/cancel/` | Builder | Self-cancel ad request, release booked slot / hold, and trigger refund |
| `POST` | `/api/builder/advertise/<id>/edit-request/` | Builder / Admin | Propose modifications to live approved ad (Zero Downtime, 1-lifetime quota) |
| `POST` | `/api/builder/advertise/<id>/edit-request/cancel/` | Builder / Admin | Cancel in-flight staging edit request before review; restores 1-lifetime quota |

### Workflow Highlights
- **Approved Project Requirement**: When linking a project (`projectId`), the system validates that `moderation_status == "approved"` and `is_active == True`. Unapproved projects are rejected with a clear 400 error.
- **Dynamic Click-Through Redirection**: Homepage hero banners for builder projects automatically target `/projects/{project_id}`.
- **Continuous Multi-Day Guarantee**: Every date between `startDate` and `startDate + durationDays - 1` is pre-validated for capacity before booking.
- **15-Minute Checkout Hold**: Mutex-guarded hold locks slots during Razorpay checkout.
- **48-Hour Approval Countdown**: After admin review, builder has 48 hours to finalize payment before slots release.
- **Zero-Downtime Staging Edits (Approach B)**: Once live, the banner remains on the homepage hero slider while proposed changes undergo admin review (`POST /edit-request/`). On approval, modifications merge atomically with dynamic end-date recalculation (`end_date = start_date + duration_days`).
- **Real-Time Sold-Out & Deactivation Auto-Pause**: If a linked project sells out (`available_units == 0`) or is deactivated, active banner campaigns automatically pause to avoid wasting impressions, and an In-App notification is dispatched to the builder. When units are replenished, campaigns automatically resume.
- **Performance Analytics Alert**: Upon campaign completion, the builder is notified of impressions, clicks, CTR, and a direct one-click re-booking link.
