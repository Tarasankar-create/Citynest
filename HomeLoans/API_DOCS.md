# 🏦 HomeLoans API Documentation

The **HomeLoans** module powers CityNest's bank loan comparisons, interactive mathematical EMI calculation engine, and customer loan application / CRM pipeline.

---

## 1. Endpoints Overview

| Method | Endpoint | Auth Required | Description |
|---|---|---|---|
| `GET` | `/api/home-loans/admin/banks/` | Authenticated (User / Admin) | List all Admin bank listings with sub-loan types, rates, contacts, and checklists (returns `[]` if none exist). |
| `POST` | `/api/home-loans/admin/banks/` | Admin Only | Add a new custom bank listing (supports camelCase and snake_case). |
| `GET` | `/api/home-loans/admin/banks/<id>/` | Authenticated (User / Admin) | Retrieve a single bank listing. |
| `PATCH` | `/api/home-loans/admin/banks/<id>/` | Admin Only | Update bank listing details. |
| `DELETE` | `/api/home-loans/admin/banks/<id>/` | Admin Only | Delete a bank listing. |
| `GET` | `/api/home-loans/banks/` | Public | List active bank partners with rates, max tenure, and filtering (`?max_rate=8.5&search=HDFC`). |
| `GET` | `/api/home-loans/banks/<id_or_slug>/` | Public | Detailed bank scheme profile with products, eligibility, and document requirements. |
| `POST` | `/api/home-loans/calculator/calculate/` | Public | Compute monthly EMI, interest vs principal ratio, and 1-30 year amortization schedule. |
| `POST` | `/api/home-loans/request-callback/` | Public / Auth | Submit 30-minute instant callback request. |
| `GET` | `/api/home-loans/request-callback/` | Authenticated | List callback requests with lifecycle status (`pending`, `in_progress`, `completed`, `cancelled`). Users see own; Admins/Agents see all. |
| `GET` | `/api/home-loans/request-callback/<id>/` | Authenticated | Retrieve single callback request details and status. |
| `PATCH` | `/api/home-loans/request-callback/<id>/` | Authenticated | Update callback status (`in_progress`, `completed`, `cancelled`) and notes. |
| `POST` | `/api/home-loans/applications/` | Public / Auth | Submit home loan application lead (co-applicants supported). |
| `GET` | `/api/home-loans/applications/` | Authenticated | List submitted applications (User sees own; Agent / Admin sees assigned / all). |
| `GET` | `/api/home-loans/applications/<id>/` | Authenticated | Retrieve application details. |
| `PATCH` | `/api/home-loans/applications/<id>/` | Agent / Admin | Update application status (`document_collection`, `sanctioned`, `disbursed`, etc.) and sanctioned rate/amount. |

---

## 1.1 Admin Custom Bank Listing Management (CityNest Admin Portal)

Used directly by the **Admin Bank Listing** page. Supports both **camelCase** and **snake_case** for full frontend React compatibility.

### Add New Bank Listing (`POST /api/home-loans/admin/banks/`)

```http
POST /api/home-loans/admin/banks/
Authorization: Bearer <admin_access_token>
Content-Type: application/json
```

#### Request Payload (camelCase as used by Frontend)
```json
{
  "bankName": "HDFC Bank",
  "loanType": "Home Loan",
  "subLoanType": "Flat",
  "interestRate": "8.5",
  "contactPerson": "Mr. Rajesh Kumar",
  "mobileNumber": "9876543210",
  "email": "home@hdfc.com",
  "eligibility": "Salaried employees with min. ₹25,000 monthly income, age 21-60 years",
  "documentChecklist": [
    { "id": "1", "name": "Identity Proof (Aadhar/PAN)" },
    { "id": "2", "name": "Address Proof" },
    { "id": "3", "name": "Salary Slips (Last 3 Months)" },
    { "id": "4", "name": "Bank Statements (Last 6 Months)" },
    { "id": "5", "name": "Form 16 / ITR" },
    { "id": "6", "name": "Property Documents" }
  ]
}
```

#### Response (`201 Created`)
```json
{
  "id": 1,
  "bankName": "HDFC Bank",
  "loanType": "Home Loan",
  "subLoanType": "Flat",
  "interestRate": "8.50",
  "contactPerson": "Mr. Rajesh Kumar",
  "mobileNumber": "9876543210",
  "email": "home@hdfc.com",
  "eligibility": "Salaried employees with min. ₹25,000 monthly income, age 21-60 years",
  "documentChecklist": [
    { "id": "1", "name": "Identity Proof (Aadhar/PAN)" },
    { "id": "2", "name": "Address Proof" }
  ],
  "is_active": true,
  "createdAt": "2026-09-10T11:00:00.000000Z"
}
```

### List All Bank Listings (`GET /api/home-loans/admin/banks/`)

* Query filters supported:
  * `?search=hdfc` (searches bank name, contact person, email, mobile)
  * `?sub_loan_type=Flat` (or `?subLoanType=Flat`)
  * `?is_active=true`


---

## 2. Interactive EMI Calculation Engine

### Request
```http
POST /api/home-loans/calculator/calculate/
Content-Type: application/json

{
  "loan_amount": 5000000,
  "interest_rate": 8.50,
  "tenure_years": 20
}
```

### Response (`200 OK`)
```json
{
  "loan_amount": 5000000.0,
  "interest_rate_percentage": 8.5,
  "tenure_years": 20,
  "monthly_emi": 43391.16,
  "total_interest_payable": 5413878.8,
  "total_amount_payable": 10413878.8,
  "interest_to_principal_ratio": 108.3,
  "amortization_schedule": [
    {
      "year": 1,
      "principal_paid": 100780.88,
      "interest_paid": 419913.04,
      "total_payment_year": 520693.92,
      "closing_balance": 4899219.12
    },
    ...
  ]
}
```

---

## 3. Submit Loan Application

### Request
```http
POST /api/home-loans/applications/
Content-Type: application/json

{
  "bank": 1,
  "applicant_name": "Rahul Sharma",
  "mobile": "9876543210",
  "email": "rahul.sharma@example.com",
  "city": "Bhubaneswar",
  "employment_type": "Salaried",
  "monthly_income": 85000,
  "existing_emi": 12000,
  "loan_amount_required": 4500000,
  "loan_tenure_years": 20,
  "property_value": 6000000,
  "property_type": "Flat / Apartment",
  "has_co_applicant": true,
  "co_applicant_name": "Priya Sharma",
  "co_applicant_income": 45000
}
```

### Response (`201 Created`)
```json
{
  "message": "Your home loan application #HLN0809260001 has been submitted successfully.",
  "data": {
    "application_id": "HLN0809260001",
    "status": "new",
    "bank_name": "HDFC Bank",
    "applicant_name": "Rahul Sharma",
    "loan_amount_required": "4500000.00",
    "loan_tenure_years": 20,
    "created_at": "2026-09-08T17:38:25.123456Z"
  }
}
```

---

## 4. 30-Minute Instant Callback Request & Status Tracking

### 4.1 Submit Callback Request (`POST /api/home-loans/request-callback/`)
- **Auth**: Public / Guest or Authenticated.
- **Payload**:
```json
{
  "name": "Rohan Sharma",
  "phone": "9876543210",
  "email": "rohan@example.com",
  "reason": "Loan Eligibility Check",
  "preferredDate": "2026-10-05",
  "preferredTime": "11:00 AM",
  "message": "Need loan for flat purchase in Patia, Bhubaneswar"
}
```
- **Response (`201 Created`)**:
```json
{
  "success": true,
  "message": "Callback request submitted! Our loan advisor will call you at 9876543210 within 30 minutes.",
  "application_id": "HLN0809260002",
  "enquiry_id": 42,
  "data": {
    "id": 42,
    "enquiry_id": 42,
    "application_id": "HLN0809260002",
    "name": "Rohan Sharma",
    "phone": "9876543210",
    "email": "rohan@example.com",
    "topic": "Loan Eligibility Check",
    "preferred_date": "2026-10-05",
    "preferred_time": "11:00 AM",
    "status": "pending",
    "status_display": "Pending"
  }
}
```

### 4.2 List / Check Callback Status (`GET /api/home-loans/request-callback/`)
- **Auth Required**: `Bearer <token>`
- **Behavior**:
  - Regular Users: Returns only their own callback requests.
  - Admins & CityNest Agents: Returns all callback requests with filtering (`?status=...`, `?search=...`).
- **Response (`200 OK`)**:
```json
{
  "count": 1,
  "results": [
    {
      "id": 42,
      "enquiry_id": 42,
      "application_id": "HLN0809260002",
      "name": "Rohan Sharma",
      "phone": "9876543210",
      "email": "rohan@example.com",
      "city": "Bhubaneswar",
      "topic": "Loan Eligibility Check",
      "preferred_date": "2026-10-05",
      "preferred_time": "11:00 AM",
      "message": "Topic: Loan Eligibility Check. Preferred: 2026-10-05 11:00 AM. Message: Need loan for flat purchase",
      "status": "in_progress",
      "status_display": "In Progress",
      "admin_notes": "Loan advisor assigned. Spoke with client.",
      "created_at": "2026-09-30T12:00:00Z",
      "updated_at": "2026-09-30T12:15:00Z"
    }
  ]
}
```

### 4.3 Update Callback Status (`PATCH /api/home-loans/request-callback/<id>/` or `/api/home-loans/request-callback/`)
- **Auth Required**: `Bearer <token>`
- **Permissions**:
  - **Admins & Agents**: Can update status to `in_progress`, `completed`, `cancelled`, and add `admin_notes`.
  - **User (Requester)**: Can update preferred date/time, add message, or cancel (`"status": "cancelled"`).
- **Request Payload**:
```json
{
  "status": "in_progress",
  "admin_notes": "Advisor called customer, agreed on callback at 4 PM"
}
```
- **Supported Status Values**:
  - `"pending"` / `"new"` -> `pending` ("Pending")
  - `"in_progress"` / `"inprogress"` / `"contacted"` -> `in_progress` ("In Progress")
  - `"complete"` / `"completed"` / `"resolved"` / `"closed"` -> `completed` ("Completed")
  - `"cancelled"` / `"canceled"` -> `cancelled` ("Cancelled")
- **Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "Callback request updated successfully.",
  "data": {
    "id": 42,
    "status": "in_progress",
    "status_display": "In Progress",
    "admin_notes": "Advisor called customer, agreed on callback at 4 PM",
    "updated_at": "2026-09-30T12:20:00Z"
  }
}
```

