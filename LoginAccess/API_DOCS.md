# LoginAccess API Documentation

Complete API reference for the **`LoginAccess`** application in CityNest.
This module handles authentication, role-based user registrations, OTP verifications, password management, profile administration, payment link generation for clients, in-app notifications, and complete lifecycle management of City Nest Field Agents.

---

## 🚀 Base URL & Global Conventions

- **Base URL**: `/api/auth/`
- **Protected Endpoints**: Require Bearer token authentication header:
  ```http
  Authorization: Bearer <access_token>
  ```
- **Content Types**:
  - Standard JSON endpoints: `Content-Type: application/json`
  - Endpoints with file uploads (KYC, certificates, avatars): `Content-Type: multipart/form-data`
- **Error Format**:
  All errors follow standardized DRF responses:
  ```json
  {
    "detail": "Error description here"
  }
  ```
  or field-specific validation errors:
  ```json
  {
    "field_name": ["This field is required."]
  }
  ```

---

## 📑 Summary of Endpoints

### 🔐 Authentication & Public Registration
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/register/` | Public | Multi-role user registration (`BUYER`, `OWNER`, `BUILDER_AGENT`, `BUILDER`, `SERVICE_PROVIDER`) |
| `POST` | `/api/auth/login/` | Public | Login with mobile number and password |
| `POST` | `/api/auth/logout/` | Public / Auth | Logout user, blacklists JWT refresh token & clears FCM push tokens |
| `POST` | `/api/auth/login/request-otp/` | Public | Request an OTP for passwordless login |
| `POST` | `/api/auth/login/verify-otp/` | Public | Verify login OTP and obtain JWT tokens |
| `POST` | `/api/auth/otp/resend/` | Public | Resend OTP via mobile SMS or email (30s cooldown) |
| `POST` | `/api/auth/otp/email/verify/` | Public | Verify email OTP & obtain login tokens |
| `POST` | `/api/auth/otp/phone/verify/` | Public | Verify phone OTP |

### 💳 Public Payments (Razorpay)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/payment/order/` | Public | Create Razorpay order for registered paid user |
| `POST` | `/api/auth/payment/verify/` | Public | Verify Razorpay payment signature & activate subscription |

### 👤 Profile & Account Deletion
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/profile/` | Authenticated | Retrieve current user profile |
| `PATCH` | `/api/auth/profile/` | Authenticated | Update user profile details. **Allowed while unverified; legal identity fields (`pan_number`, `aadhar_number`, `gst_number`, `cin_number`) locked once verified.** |
| `POST` | `/api/auth/profile/avatar/` | Authenticated | Upload or replace user profile avatar/image |
| `POST`/`DELETE` | `/api/auth/delete-account/` | Authenticated | Self-service account deletion (supports OTP or password confirmation) |

### 🆔 Automated KYC & KYB Verification (Digio Live Integration)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/profile/request-verification/` | Authenticated | **Option A (Instant)**: Verify credentials live against NSDL/UIDAI/GSTN registry (30s cooldown) |
| `GET` | `/api/auth/profile/verification-status/` | Authenticated | Check KYC/KYB state, missing fields, flagged documents, and verification banner |
| `POST` | `/api/auth/profile/request-aadhaar-otp/` | Authenticated | **Method 2 (Step 1)**: Initiate Aadhaar OTP via UIDAI (60s cooldown, max 4 attempts / 15 min) |
| `POST` | `/api/auth/profile/verify-aadhaar-otp/` | Authenticated | **Method 2 (Step 2)**: Verify 6-digit Aadhaar OTP (3-strike brute-force lockout, UIDAI name check) |
| `POST` | `/api/auth/profile/verify-cin/` | Authenticated | **Dedicated CIN Verification**: Verify 21-character CIN live against MCA/ROC registry for commercial accounts |

### 🔔 In-App Notifications
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/notifications/` | Authenticated | List all inbox notifications for the user |
| `PATCH` | `/api/auth/notifications/<id>/read/` | Authenticated | Mark a notification as read |
| `POST` | `/api/auth/notifications/mark-all-read/` | Authenticated | Mark all notifications as read |
| `POST` | `/api/auth/notifications/send/` | Admin Only | Broadcast or send direct in-app notification |

### ⚙️ Admin User Management & Client Verification
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/admin/users/` | Admin Only | List all registered clients/users with search & filters |
| `GET` | `/api/auth/admin/users/<user_id>/` | Admin Only | Retrieve client details, documents, subscription status, and created items portfolio |
| `GET` | `/api/auth/admin/users/<user_id>/items/` | Admin Only | Itemized created listings, ads, services, projects and per-item interactions |
| `PATCH` | `/api/auth/admin/users/<user_id>/` | Admin Only | Update client details |
| `POST` | `/api/auth/admin/users/<user_id>/verification/` | Admin Only | Verify or reject client account |
| `GET` | `/api/auth/admin/users/<user_id>/notes/` | Admin Only | Get admin notes on client |
| `POST` | `/api/auth/admin/users/<user_id>/notes/` | Admin Only | Add internal admin note on client |
| `POST` | `/api/auth/admin/users/bulk-suspend/` | Admin Only | Bulk suspend user accounts |
| `GET` | `/api/auth/admin/users/<user_id>/payment-details/` | Admin Only | View client's selected plan, price, and payment link status |
| `POST` | `/api/auth/admin/users/<user_id>/generate-payment/` | Admin Only | Generate Razorpay payment link & notify client |
| `GET`/`POST` | `/api/admin/users/<user_id>/sync-payment/` | Admin Only | Force-reconcile Razorpay payment link & activate user/plan |
| `GET`/`POST` | `/api/auth/sync-payment/` | Authenticated | User self-service payment status reconciliation with Razorpay |

### 💼 Admin Subscription & Role Plans
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/admin/role-plans/` | Admin Only | List all role pricing plans |
| `POST` | `/api/auth/admin/role-plans/` | Admin Only | Create a new role pricing plan |
| `PATCH` | `/api/auth/admin/role-plans/<id>/` | Admin Only | Update an existing role pricing plan |

### 🛡️ City Nest Agent Management (Admin & Agent)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/admin/city-nest-agents/` | Admin Only | List all City Nest Agents (supports `?search=...`) |
| `POST` | `/api/auth/admin/city-nest-agents/` | Admin Only | Onboard / Add new Agent with auto-credentials & docs |
| `GET` | `/api/auth/admin/city-nest-agents/<user_id>/` | Admin Only | Retrieve agent profile, documents, and status |
| `PATCH` | `/api/auth/admin/city-nest-agents/<user_id>/` | Admin Only | Update agent profile (DOJ, Job Type, Bio, Mobile, Email) |
| `POST` | `/api/auth/admin/city-nest-agents/<user_id>/profile-image/` | Admin Only | Upload or replace agent avatar |
| `DELETE` | `/api/auth/admin/city-nest-agents/<user_id>/profile-image/` | Admin Only | Remove agent avatar |
| `PATCH` | `/api/auth/admin/city-nest-agents/<user_id>/address/` | Admin Only | Update agent address details |
| `POST` | `/api/auth/admin/city-nest-agents/<user_id>/toggle-status/` | Admin Only | Toggle agent between active and inactive |
| `POST` | `/api/auth/admin/city-nest-agents/<user_id>/documents/` | Admin Only | Admin upload or replace KYC documents |
| `POST` | `/api/auth/admin/city-nest-agents/<user_id>/set-password/` | Admin Only | Admin reset agent password |
| `DELETE` | `/api/auth/admin/city-nest-agents/<user_id>/` | Admin Only | Delete agent account with audit reason & notes |
| `POST` | `/api/auth/city-nest-agent/documents/` | Agent Only | Agent self-service document upload |

---

## 👥 Roles & Registration Requirements

### Supported Roles
1. `BUYER` - Regular buyer/tenant.
2. `OWNER` - Property owner listing personal properties.
3. `BUILDER_AGENT` - Commercial broker/agent.
4. `BUILDER` - Developer/construction firm.
5. `SERVICE_PROVIDER` - Home inspection, legal, or maintenance vendor.
6. `CITY_NEST_AGENT` - Internal field agent *(admin-created only)*.

Role aliases such as `"BUILDER AGENT"`, `"SERVICE PROVIDER"`, and `"CITY NEST AGENT"` are automatically normalized by the API.

### Common Registration Fields
All public registrations require:
```json
{
  "full_name": "Amit Sharma",
  "mobile_number": "9876543210",
  "email": "amit@example.com",
  "role": "BUYER"
}
```
*Note: `name` is accepted as an alias for `full_name`. Password is not required at registration.*

### Role-Specific Document & Field Requirements
- **BUYER**:
  - `plan_type`: `FREE` or `PAID`
  - `terms_accepted`: `true`
- **OWNER**:
  - `electric_bill`: File (PDF, JPG, PNG, WebP; max 5MB)
  - `pan_number`: String (10 alphanumeric)
  - `aadhar_number`: String (12 digits)
  - `plan_type`: `FREE` or `PAID`
  - `terms_accepted`: `true`
- **BUILDER_AGENT**:
  - `rera_certificate`: File
  - `rera_number`: String
  - `trade`: String
  - `gst_number`: String
  - `pan_number`: String
  - `aadhar_number`: String
  - `license_number`: String
  - `plan_type`: `FREE` or `PAID`
  - `terms_accepted`: `true`
- **BUILDER**:
  - `pan_number`: String (10 alphanumeric - **Mandatory**)
  - `aadhar_number`: String (12 digits - **Mandatory**)
  - `terms_accepted`: `true` (**Mandatory**)
  - `rera_certificate`: File (Optional - uploading and verifying unlocks the **"RERA Approved"** trust badge for posted projects)
  - `rera_number`: String (Optional developer/firm RERA registration number)
  - `plan_type`: `FREE` or `PAID`
- **SERVICE_PROVIDER**:
  - `pan_number` (alias `panNumber`): String
  - `aadhar_number` (aliases `aadharNumber`, `adhar_number`, `adharNumber`, `adharnumber`): String
  - `pan_card` (aliases `panCard`, `pancard`): File (optional/recommended upload)
  - `aadhar_card` (aliases `aadharCard`, `adharcard`, `adhar_card`, `adhaar_card`, `adharCard`): File (optional/recommended upload)
  - `plan_type`: `FREE` or `PAID`
- **CITY_NEST_AGENT**:
  - *Cannot self-register.* Admin creates agent via `/api/auth/admin/city-nest-agents/`.
  - Required KYC: `pan_number`, `aadhar_number`, and identity documents.

### Verification Rules
- `BUYER`: Automatically active (`is_active=True`) and verified (`verification_status="VERIFIED"`).
- `OWNER`, `BUILDER_AGENT`, `BUILDER`, `SERVICE_PROVIDER`: Created with `verification_status="UNVERIFIED"` and `is_active=True`. Verification is 100% automated via live government registry APIs (Aadhaar OTP via UIDAI, PAN via NSDL/ITD, GSTIN via GSTN). Zero manual admin review queue.
- `CITY_NEST_AGENT`: Admin-created internal staff, auto-verified, `is_active=True`.
- **Paid Users**: Accounts with paid plans require payment completion (`payment_status="PAID"`) or active subscription before paid plan benefits activate.

---

## 💰 Subscription Plans Integration

Pricing and subscription plans are centrally defined in the **`Subscriptions`** module (`SubscriptionPlan`).
During registration (`POST /api/auth/register/`), clients can provide:
- `plan_id`: (Recommended) ID of the active `SubscriptionPlan`.
- `plan_type`: (`FREE` or `PAID`) Automatically resolves the active free or paid plan for the chosen role.

### Lifecycle:
1. When a user registers, a `UserSubscription` record is automatically created in `Subscriptions`.
2. **FREE Plans**: Activated immediately with trial days and quota allotments.
3. **PAID Plans**: A Razorpay order is prepared. The user completes payment via checkout, after which the subscription activates and the user is permitted to log in (once admin verifies).
4. **Admin Payment Link Generation**: For clients registered under a paid plan, the admin can view the selected plan and generate a direct Razorpay checkout link (`payment_link`) from the Admin Dashboard with one click.

---

# 1. Public Authentication & Registration APIs

## 1.1 Register User
`POST /api/auth/register/`  
**Content-Type**: `multipart/form-data`

### BUYER Free Plan Request
```json
{
  "full_name": "Amit Sharma",
  "mobile_number": "9876543210",
  "email": "amit@example.com",
  "role": "BUYER",
  "plan_type": "FREE",
  "terms_accepted": true
}
```

### OWNER Free Plan Request
```json
{
  "full_name": "Priya Owner",
  "mobile_number": "9876543211",
  "email": "owner@example.com",
  "role": "OWNER",
  "plan_type": "FREE",
  "terms_accepted": true,
  "pan_number": "ABCDE1234F",
  "aadhar_number": "123456789012",
  "electric_bill": "<file>"
}
```

### BUILDER_AGENT Paid Plan Request
```json
{
  "full_name": "Rahul Agent",
  "mobile_number": "9876543212",
  "email": "builderagent@example.com",
  "role": "BUILDER_AGENT",
  "plan_type": "PAID",
  "terms_accepted": true,
  "rera_number": "RERA12345",
  "trade": "Real Estate",
  "gst_number": "22ABCDE1234F1Z5",
  "pan_number": "ABCDE1234F",
  "aadhar_number": "123456789012",
  "license_number": "LIC12345",
  "rera_certificate": "<file>"
}
```

### Success Response: Free Plan (`201 Created`)
```json
{
  "message": "Registered successfully",
  "user": {
    "user_id": "BU0206260001",
    "name": "Amit Sharma",
    "email": "amit@example.com",
    "mobile_number": "9876543210",
    "role": "BUYER",
    "plan_type": "FREE",
    "terms_accepted": true,
    "verification_status": "VERIFIED",
    "payment_status": "NOT_REQUIRED",
    "trial_ends_at": "2026-06-09T10:00:00Z",
    "subscription_ends_at": null,
    "listings_deactivate_at": null,
    "razorpay_order_id": null,
    "registered_at": "2026-06-02T10:00:00Z"
  }
}
```

### Success Response: Paid Plan (`201 Created`)
```json
{
  "message": "Registered successfully",
  "user": {
    "user_id": "BA0206260001",
    "name": "Rahul Agent",
    "email": "builderagent@example.com",
    "mobile_number": "9876543212",
    "role": "BUILDER_AGENT",
    "plan_type": "PAID",
    "verification_status": "PENDING",
    "payment_status": "PENDING",
    "razorpay_order_id": "order_QABC123"
  },
  "razorpay_order": {
    "id": "order_QABC123",
    "amount": 99900,
    "currency": "INR",
    "status": "created"
  }
}
```

---

## 1.2 OTP-Based Login (Default For All Users)
All user types (`BUYER`, `OWNER`, `BUILDER`, `BUILDER_AGENT`, `SERVICE_PROVIDER`, `CITY_NEST_AGENT`, `ADMIN`) log in securely using OTP sent simultaneously to **both** their registered **email address** and **mobile phone number**.

### Step 1: Request Login OTP
`POST /api/auth/login/request-otp/`  
*(alias: `POST /api/auth/login/` with only `identifier` / `mobile_number` / `email`)*
```json
{
  "identifier": "9876543210",
  "channel": "both"
}
```
*Note:*
- `identifier`: User's mobile number, email, or user ID.
- `channel`: (Optional) `"both"` (default), `"email"`, or `"mobile"`.
- **Anti-Flooding**: Enforces a 30-second cooldown between consecutive OTP requests.

**Response (`200 OK`)**:
```json
{
  "message": "OTP sent to both registered email and mobile number successfully.",
  "delivery_method": "both",
  "email": "amit@example.com",
  "mobile_number": "9876543210"
}
```

### Step 2: Verify OTP & Obtain Tokens
`POST /api/auth/login/verify-otp/`  
*(alias: `POST /api/auth/login/` with `identifier` + `otp`)*
```json
{
  "identifier": "9876543210",
  "otp": "123456"
}
```
*Note:*
- **Brute-Force Protection**: 5-strike lockout. After 5 incorrect attempts, the OTP is invalidated.
**Response (`200 OK`)**:
```json
{
  "refresh": "<refresh_jwt_token>",
  "access": "<access_jwt_token>",
  "user": {
    "user_id": "BU0206260001",
    "name": "Amit Sharma",
    "mobile_number": "9876543210",
    "email": "amit@example.com",
    "role": "BUYER",
    "is_admin": false,
    "verification_status": "VERIFIED"
  }
}
```

---

## 1.3 Password-Based Login (Optional / Legacy Fallback)
`POST /api/auth/login/`  
**Content-Type**: `application/json`

Users or administrators with a configured password can optionally authenticate directly:
```json
{
  "mobile_number": "9876543210",
  "password": "StrongPass123"
}
```
**Response (`200 OK`)**:
```json
{
  "refresh": "<refresh_jwt_token>",
  "access": "<access_jwt_token>",
  "user": {
    "user_id": "BU0206260001",
    "name": "Amit Sharma",
    "mobile_number": "9876543210",
    "email": "amit@example.com",
    "role": "BUYER",
    "is_admin": false,
    "verification_status": "VERIFIED"
  }
}
```

---

## 1.4 Resend OTP & Verification
- **Resend OTP**: `POST /api/auth/otp/resend/`
  ```json
  {"mobile_number": "9876543210"}
  ```
  or
  ```json
  {"email": "amit@example.com"}
  ```
- **Verify Email OTP**: `POST /api/auth/otp/email/verify/`
  ```json
  {"email": "amit@example.com", "email_otp": "123456"}
  ```
- **Verify Phone OTP**: `POST /api/auth/otp/phone/verify/` (alias `/api/auth/otp/verify/`)
  ```json
  {"mobile_number": "9876543210", "otp": "123456"}
  ```

---

## 1.5 Password Reset Flow

### Step 1: Request Reset OTP
`POST /api/auth/password-reset/request-otp/`
```json
{
  "mobile_number": "9876543210"
}
```
*(or `{"email": "amit@example.com"}`)*

### Step 2: Verify Reset OTP
`POST /api/auth/password-reset/verify-otp/`
```json
{
  "identifier": "9876543210",
  "otp": "123456"
}
```

### Step 3: Confirm New Password
`POST /api/auth/password-reset/confirm/`
```json
{
  "identifier": "9876543210",
  "new_password": "NewStrongPassword456!"
}
```

---

## 1.6 User Logout
`POST /api/auth/logout/`  
**Headers**: `Authorization: Bearer <access_token>` (optional if refresh token provided)  
**Content-Type**: `application/json`

### Request Body
```json
{
  "refresh": "<refresh_jwt_token>"
}
```

### Response (`200 OK`)
```json
{
  "message": "Logged out successfully."
}
```
*Action*: Blacklists the provided refresh token in the SimpleJWT blacklist and clears active push notification tokens (`fcm_token`) registered for the device.

---

# 2. Payment Checkout APIs (Razorpay)

## 2.1 Create Payment Order
`POST /api/auth/payment/order/`
```json
{
  "user_id": "BA0206260001"
}
```
**Response (`200 OK`)**:
```json
{
  "message": "Payment order created successfully",
  "razorpay_order": {
    "id": "order_QABC123",
    "amount": 99900,
    "currency": "INR",
    "status": "created"
  }
}
```

## 2.2 Verify Payment Signature
`POST /api/auth/payment/verify/`
```json
{
  "user_id": "BA0206260001",
  "razorpay_order_id": "order_QABC123",
  "razorpay_payment_id": "pay_QXYZ123",
  "razorpay_signature": "generated_signature_hash"
}
```
**Response (`200 OK`)**:
```json
{
  "message": "Payment verified successfully",
  "user": {
    "user_id": "BA0206260001",
    "name": "Rahul Agent",
    "email": "builderagent@example.com",
    "mobile_number": "9876543212",
    "role": "BUILDER_AGENT",
    "plan_type": "PAID",
    "payment_status": "PAID"
  }
}
```

---

# 3. User Profile & Settings APIs

## 3.1 Get & Update Current Profile
- `GET /api/auth/profile/` (requires `Authorization: Bearer <token>`)
  - Returns complete user profile including KYC fields, document URLs, and subscription status:
    - **Personal & KYC Info**: `name`, `fullName`, `email`, `mobile_number`, `mobile`, `phone`, `role`, `city`, `full_address`, `pincode`, `profile_image_url`, `pan_number`, `aadhar_number`, etc.
    - **Subscription Details**:
      - `plan`, `planName`, `plan_name`, `subscriptionPlan`, `subscription_plan`: Resolved subscription plan name. If an admin has generated an individual plan/payment link for the user, displays the new pending plan name; otherwise displays the active plan name.
      - `active_plan`, `activePlan`, `active_plan_name`, `activePlanName`: Currently/previously active subscription plan name.
      - `pending_plan`, `pendingPlan`: Full plan details of the admin-assigned pending plan (or `null` if none pending).
      - `pending_plan_name`, `pending_plan_id`, `pending_amount`, `pendingPaymentAmount`.
      - `has_pending_plan`, `hasPendingPlan`: Boolean indicating if an admin plan assignment is awaiting payment.
      - `assigned_plan`, `assignedPlan`: Object representing the pending or active plan.
      - `has_pending_payment_link`, `hasPendingPaymentLink`: Boolean flag indicating if direct payment is required.
      - `payment_link`, `paymentLink`, `payment_link_id`, `paymentLinkId`: Direct Razorpay payment link.
      - `planExpiry`, `plan_expiry`, `planDuration`, `plan_duration`, `joinDate`, `join_date`.
      - **Multi-Plan Breakdown (Taken & Available Plans)**:
        - `taken_plans` / `takenPlans`: Complete list of all plans taken by this user (`SUBSCRIPTION`, `POST_PLAN`, `VERIFIED_TAG`, `SHOW_ON_TOP`), including status (`ACTIVE`, `PENDING_PAYMENT`, `EXPIRED`), days remaining, quotas, and expiration.
        - `taken_plans_by_type` / `takenPlansByType`: Grouped dictionary into `subscription_plans`, `post_plans`, `verified_tag_plans`, and `show_on_top_plans`.
        - `available_plans` / `availablePlans`: Role- and category-specific plans configured by Admin, annotated with `is_taken`, `taken_status`, `is_current_active`, `is_pending_payment`, and `days_remaining`.
        - `available_plans_by_type` / `availablePlansByType`: Grouped dictionary of available plans by product category.
        - `current_subscription_plan` / `currentSubscriptionPlan`: Active base subscription plan details (or `null`).
        - `current_post_plan` / `currentPostPlan`: Active ad-post booster pack details (or `null`).
        - `current_verified_tag_plan` / `currentVerifiedTagPlan`: Active physical property verification package details (or `null`).
        - `current_show_on_top_plan` / `currentShowOnTopPlan`: Active show on top featured placement boost details (or `null`).
        - Status flags: `has_active_post_plan`, `has_active_verified_tag`, `has_active_show_on_top`, `has_active_plan`.
        - Cumulative quota counters: `total_allowed_listings`, `total_active_listings`, `remaining_listings`, `can_post_listing`.
- `PATCH /api/auth/profile/`
  ```json
  {
    "name": "Amit Kumar Sharma",
    "email": "amit.kumar@example.com",
    "pan_number": "ABCDE1234F",
    "aadhar_number": "123456789012"
  }
  ```
  *(Also accepts multipart file uploads for `pan_card`, `panCard`, `aadhar_card`, `aadharCard`, `adharcard`, etc.)*

  > **🔒 Profile Locking Rule**:
  > - **Unverified Accounts**: Property posters (`CITY_NEST_AGENT`, `OWNER`, `SELLER`, `BUILDER`) can freely edit and refine their profile information and upload/replace documents before verification.
  > - **Verified Accounts (`is_verified = True`)**: Once verification is approved, legal identity and KYC fields (`name`, `email`, `mobile_number`, `pan_number`, `aadhar_number`, `gst_number`, uploaded KYC certificates) are **strictly locked against edits** to preserve KYC integrity:
  >   ```json
  >   {
  >     "detail": "Profile is verified and locked against edits. Once verification is complete, profile details cannot be changed.",
  >     "code": "PROFILE_LOCKED_VERIFIED",
  >     "is_verified": true
  >   }
  >   ```
  >   *(Returns HTTP `403 Forbidden`)*
  > - **Address & Location Edits**: Non-KYC profile fields (`city`, `locality`, `pincode`, `full_address`, `landmark`, `bio`, notification preferences) remain freely editable post-verification across all roles.
  > - **CIN Verification Exception for Commercial Roles**: Because CIN is an optional booster, commercial entities (`BUILDER`, `BUILDER_AGENT`, `SERVICE_PROVIDER`) who already achieved verified status via mandatory PAN/Aadhaar/GSTIN are allowed to submit and verify their Corporate Identification Number (`cin_number`) via `PATCH /api/auth/profile/`, `POST /api/auth/profile/request-verification/`, or `POST /api/auth/profile/verify-cin/` without triggering `PROFILE_LOCKED_VERIFIED`. All core legal identity fields (`pan_number`, `aadhar_number`, `gst_number`, `name`) remain strictly locked against tampering.
  > - Consumers (`BUYER`) and platform administrators retain full edit privileges.

## 3.2 Change Password (Logged-in User)
`POST /api/auth/change-password/`  
*(alias `/api/auth/profile/change-password/`)*
```json
{
  "old_password": "CurrentPassword123!",
  "new_password": "NewStrongPassword456!",
  "confirm_password": "NewStrongPassword456!"
}
```

## 3.3 Upload Profile Avatar
`POST /api/auth/profile/avatar/`  
*(aliases: `/profile-image/`, `/upload-image/`)*  
**Content-Type**: `multipart/form-data`
- `profile_image`: File (JPG, PNG, WebP; max 5MB)

## 3.4 Delete Account (Self-Service)
`POST /api/auth/delete-account/`  
`DELETE /api/auth/delete-account/`  
*(aliases: `POST /api/auth/profile/delete-account/`, `DELETE /api/auth/profile/delete-account/`, `DELETE /api/auth/profile/`)*  
**Headers**: `Authorization: Bearer <access_token>`  
**Content-Type**: `application/json`

### Request Body
```json
{
  "password": "CurrentPassword123!",
  "reason": "Relocated to another city",
  "refresh": "<optional_refresh_token_to_blacklist>"
}
```

### Response (`200 OK`)
```json
{
  "message": "Account deleted successfully.",
  "user_id": "BU0206260001",
  "status": "deactivated"
}
```

### Error Responses
- `400 Bad Request` (Incorrect password): `{"detail": "Current password is incorrect."}`
- `401 Unauthorized`: `{"detail": "Authentication credentials were not provided."}`

*Action*: Soft-deletes user account by setting `is_active = False` and `account_status = 'Banned'`, clears device `fcm_token` and OTP fields, blacklists the refresh token (if provided), and generates an audit log if the user was a field agent.

---

# 3.5 Automated KYC & KYB Identity Verification (Digio Live Integration)

CityNest features a 100% automated, production-grade KYC (Know Your Customer) and KYB (Know Your Business) verification engine powered by Digio API and official government database links (UIDAI, Income Tax Department / NSDL, GSTN, and MCA / ROC registry).

**Zero Manual Admin Review Queue**: All document numbers and credentials (Aadhaar, PAN, GSTIN, CIN) are validated mathematically and verified in real time against national government databases. No credential goes into a human review queue.

### Role Applicability Matrix
| Role | Aadhaar Verification | PAN Verification | GSTIN Verification | CIN Verification | Verification Rule |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **BUYER** | Optional / Auto-active | Optional | Not Applicable | Not Applicable | Auto-verified upon registration |
| **OWNER** | **Required** (UIDAI) | **Required** (ITD) | Not Applicable (`NOT_APPLICABLE`) | Not Applicable (`NOT_APPLICABLE`) | Verified automatically via Digio |
| **CITY_NEST_AGENT** | **Required** (UIDAI) | **Required** (ITD) | Not Applicable (`NOT_APPLICABLE`) | Not Applicable (`NOT_APPLICABLE`) | Field agent identity verification |
| **BUILDER_AGENT** | **Required** (UIDAI) | **Required** (ITD) | Required / Verified (`GSTN`) | Optional Corporate Booster (`MCA`) | Auto-verified via Digio GSTN & ITD |
| **BUILDER** | **Required** (UIDAI) | **Required** (ITD) | Required / Verified (`GSTN`) | Optional Corporate Booster (`MCA`) | Auto-verified via Digio GSTN & ITD |
| **SERVICE_PROVIDER** | **Required** (UIDAI) | **Required** (ITD) | Required / Verified (`GSTN`) | Optional Corporate Booster (`MCA`) | Auto-verified via Digio GSTN & ITD |

> **Corporate Identification Number (CIN)**:
> - Format: 21-character alphanumeric identifier registered with Ministry of Corporate Affairs (e.g. `U70102DL2018PTC123456`).
> - Suffix `'X'` or inactive ROC status flags struck-off / dissolved companies (`STRUCK_OFF`).
> - CIN is an optional corporate booster for commercial entities (`BUILDER`, `SERVICE_PROVIDER`, `BUILDER_AGENT`). Sole Proprietorships and Partnerships do not hold CIN and are verified via GSTIN + PAN without penalty.
> - Natural person roles (`OWNER`, `BUYER`, `CITY_NEST_AGENT`) never require CIN and are explicitly marked `NOT_APPLICABLE`.

### Dual-Method Verification Architecture

```
                  ┌──────────────────────────────────────────────┐
                  │       CityNest User Verification Flow        │
                  └──────────────────────┬───────────────────────┘
                                         │
                 ┌───────────────────────┴───────────────────────┐
                 ▼                                               ▼
     ┌───────────────────────┐                       ┌───────────────────────┐
     │ Option A: Direct Reg. │                       │  Method 2: Aadhaar    │
     │ PAN+Aadhaar+GSTIN+CIN │                       │     UIDAI e-KYC       │
     └───────────┬───────────┘                       └───────────┬───────────┘
                 │                                               │
                 ▼                                               ▼
     POST /request-verification/                     POST /request-aadhaar-otp/
     (Instant Registry Check)                        (UIDAI 6-digit OTP SMS)
                 │                                               │
                 ▼                                               ▼
   ┌───────────────────────────┐                     POST /verify-aadhaar-otp/
   │ NSDL/UIDAI/GSTN/MCA Gate  │                     (3-Strike Lockout & Name Match)
   └─────────────┬─────────────┘                                 │
                 │                                               │
                 └───────────────────────┬───────────────────────┘
                                         ▼
                 ┌───────────────────────────────────────────────┐
                 │       Account Status: VERIFIED                │
                 │       - Unlocks property posting (HTTP 403 ➔) │
                 │       - Unlocks service provider calendar     │
                 │       - Activates Verified Trust Badges       │
                 │       - Auto-assigns Free Plan & dispatches   │
                 │         multi-channel celebratory alerts      │
                 └───────────────────────────────────────────────┘
```

---

## 3.5.1 Option A: Instant Live Verification via Credentials
`POST /api/auth/profile/request-verification/`  
*(alias: `POST /api/auth/request-verification/`)*  
**Headers**: `Authorization: Bearer <token>`, `Content-Type: application/json` or `multipart/form-data`

Allows users to submit credential numbers (`pan_number`, `aadhar_number`, `gst_number`, `cin_number`, `rera_number`) and/or optional document scans. Credentials are mathematically validated and checked in real-time against live government registries.

#### Request Body
```json
{
  "pan_number": "ABCDE1234F",
  "aadhar_number": "987654321012",
  "gst_number": "21AAAAA0000A1Z5",
  "cin_number": "U70102DL2018PTC123456",
  "company_name": "Prestige Estates Projects Ltd"
}
```

> **Corporate PAN Support**: If the 4th character of the PAN is corporate (`C` for Company, `F` for Partnership, `L` for LLP), the system checks name matching against `company_name` (or `BuilderProfile.company_name` / `ServiceProviderProfile.business_name`), while individual PANs are checked against `user.name`.
> **GSTIN-to-PAN Linkage**: Characters 3–12 of the GSTIN must mathematically match the PAN number to prevent corporate entity spoofing.
> **CIN MCA Registry Check**: Verified against Digio MCA/ROC registry. Checks active company status, ROC location, incorporation date, and corporate entity type.

#### Response (`200 OK` - Instant Verification Success)
```json
{
  "message": "Identity verification completed successfully via live government registry. Your account is now verified.",
  "verification_status": "VERIFIED",
  "is_verified": true,
  "verification_requested_at": "2026-10-29T15:30:00Z",
  "verification_banner": {
    "status": "VERIFIED",
    "message": "Your account is verified. You have full platform access."
  },
  "details": {
    "pan": {
      "success": true,
      "status": "VALID",
      "registered_name": "PRANAB ROUT"
    },
    "aadhar": {
      "success": true,
      "status": "VALID",
      "masked_aadhar": "XXXX-XXXX-1012"
    },
    "gst": {
      "success": true,
      "status": "ACTIVE",
      "legal_name": "PRESTIGE ESTATES PROJECTS LTD"
    },
    "cin": {
      "success": true,
      "status": "VALID",
      "company_name": "PRESTIGE ESTATES PROJECTS LTD",
      "company_status": "ACTIVE",
      "incorporation_date": "2018-05-14",
      "roc": "ROC Delhi"
    }
  }
}
```

#### Error Responses
- `400 Bad Request` (Name Mismatch / Invalid Credential / Duplicate ID):
  ```json
  {
    "detail": "Name on PAN card ('SUDHIR SHARMA') does not match your registered profile name ('Pranab Rout').",
    "verification_status": "REJECTED",
    "is_verified": false
  }
  ```
- `403 Forbidden` (Suspended / Banned Account):
  ```json
  {
    "detail": "Your account is currently suspended or banned. Verification cannot be requested. Please contact support."
  }
  ```
- `429 Too Many Requests` (Anti-Flooding Cooldown):
  ```json
  {
    "detail": "Please wait at least 30 seconds before submitting another verification request."
  }
  ```
- `503 Service Unavailable` (Government Gateway Timeout / Unreachable):
  ```json
  {
    "detail": "Government verification registry (NSDL/ITD) is temporarily unreachable. Please retry in a few moments.",
    "verification_status": "UNVERIFIED",
    "is_verified": false,
    "retryable": true
  }
  ```

---

## 3.5.2 Check KYC Status & Missing Fields
`GET /api/auth/profile/verification-status/`  
*(alias: `GET /api/auth/verification-status/`)*  
**Headers**: `Authorization: Bearer <token>`

Returns granular progress on user documents, approved vs flagged items, and platform posting eligibility.

#### Response (`200 OK`)
```json
{
  "user_id": "OW0101260001",
  "role": "OWNER",
  "verification_status": "VERIFIED",
  "is_verified": true,
  "can_post_listings": true,
  "can_request_verification": false,
  "required_fields": ["pan_number", "aadhar_number"],
  "missing_fields": [],
  "is_complete": true,
  "is_rera_verified": false,
  "document_feedback": {
    "pan_number": {"status": "APPROVED"},
    "aadhar_number": {"status": "APPROVED", "mode": "DIGIO_REGISTRY"}
  },
  "verification_banner": {
    "status": "VERIFIED",
    "message": "Your account is verified. You have full platform access."
  }
}
```

---

## 3.5.3 Method 2: Aadhaar OTP Generation
`POST /api/auth/profile/request-aadhaar-otp/`  
**Headers**: `Authorization: Bearer <token>`, `Content-Type: application/json`

Dispatches a real-time 6-digit OTP from UIDAI to the mobile number registered with the citizen's Aadhaar card.

#### Request Body
```json
{
  "aadhar_number": "987654321012"
}
```

#### Response (`200 OK`)
```json
{
  "success": true,
  "transaction_id": "sim_tx_8Kj91fLp0a",
  "message": "Real OTP dispatched to your Aadhaar-registered mobile number.",
  "mode": "remote_api"
}
```

#### Throttling & Security Rules:
- **Rate Limit**: Maximum 4 OTP requests per 15 minutes (`HTTP 429 Too Many Requests`).
- **Cooldown**: Minimum 60-second cooldown between consecutive requests.
- **Session Expiry**: Generated `transaction_id` is cryptographically bound to the user session with a 10-minute TTL.

---

## 3.5.4 Method 2: Aadhaar OTP Verification & 3-Strike Lockout
`POST /api/auth/profile/verify-aadhaar-otp/`  
*(alias: `POST /api/auth/verify-aadhaar-otp/`)*  
**Headers**: `Authorization: Bearer <token>`, `Content-Type: application/json`

Verifies the 6-digit UIDAI OTP, matches legal name against account name with Indian name/surname tolerance, masks Aadhaar data, and assigns verification.

#### Request Body
```json
{
  "transaction_id": "sim_tx_8Kj91fLp0a",
  "otp": "123456"
}
```

#### Response (`200 OK` - Complete Account Verification)
```json
{
  "message": "Aadhaar verified successfully. Your account is now verified!",
  "verification_status": "VERIFIED",
  "is_verified": true,
  "details": {
    "status": "VERIFIED",
    "registered_name": "PRANAB ROUT",
    "masked_aadhar": "XXXX-XXXX-1012"
  }
}
```

#### Response (`200 OK` - Aadhaar Verified, Awaiting Role PAN Requirement)
For commercial roles (`BUILDER`, `BUILDER_AGENT`, `SERVICE_PROVIDER`) requiring both PAN and Aadhaar, completing Aadhaar OTP marks Aadhaar as approved while prompting for PAN completion without premature verification:
```json
{
  "message": "Aadhaar verified successfully! Please submit your PAN number to complete full account verification.",
  "verification_status": "UNVERIFIED",
  "is_verified": false,
  "is_aadhaar_verified": true,
  "pending_requirement": "pan_number"
}
```

#### Error Responses & 3-Strike Rule
- **Incorrect OTP (Strike 1 or 2)**:
  ```json
  {
    "detail": "Invalid OTP. (2 attempts remaining before session is revoked)."
  }
  ```
- **Max Incorrect Attempts (Strike 3 - Session Revoked)**:
  ```json
  {
    "detail": "Invalid OTP. Maximum attempts reached. Your session has been revoked. Please request a new OTP."
  }
  ```
- **Name Mismatch against UIDAI**:
  ```json
  {
    "detail": "Name on Aadhaar card ('ROHAN VERMA') does not match your registered profile name ('Pooja Sharma')."
  }
  ```

---

## 3.5.5 Corporate Identification Number (CIN) Dedicated Verification
`POST /api/auth/profile/verify-cin/`  
*(alias: `POST /api/auth/verify-cin/`)*  
**Headers**: `Authorization: Bearer <token>`, `Content-Type: application/json`

Enables commercial entities (`BUILDER`, `BUILDER_AGENT`, `SERVICE_PROVIDER`) to verify their Corporate Identification Number against the Ministry of Corporate Affairs (MCA) ROC registry. This endpoint can be called even when the account is already verified with PAN/Aadhaar/GSTIN.

#### Request Body
```json
{
  "cin_number": "U70102DL2018PTC123456",
  "company_name": "Prestige Estates Projects Ltd"
}
```
*(Aliases accepted: `cinNumber`, `companyName`, `business_name`, `businessName`)*

#### Response (`200 OK` - Success)
```json
{
  "message": "Corporate Identification Number (CIN) verified successfully via live MCA registry.",
  "is_cin_verified": true,
  "cin_number": "U70102DL2018PTC123456",
  "details": {
    "success": true,
    "status": "VALID",
    "cin": "U70102DL2018PTC123456",
    "company_name": "PRESTIGE ESTATES PROJECTS LTD",
    "company_status": "ACTIVE",
    "incorporation_date": "2018-05-14",
    "roc": "ROC Delhi",
    "company_category": "Company limited by shares",
    "company_class": "Private"
  },
  "user": {
    "user_id": "BLD-782910",
    "name": "Amit Kumar",
    "role": "BUILDER",
    "cin_number": "U70102DL2018PTC123456",
    "is_cin_verified": true
  }
}
```

#### Error Responses
- **Invalid CIN Format or Verification Failure (`400 Bad Request`)**:
  ```json
  {
    "detail": "CIN must be 21 alphanumeric characters (e.g., U70102DL2018PTC123456).",
    "field": "cin_number",
    "status": "REJECTED"
  }
  ```
- **Dissolved / Inactive Company (`400 Bad Request`)**:
  ```json
  {
    "detail": "Company associated with CIN U70102DL2018PTC123456 is STRUCK OFF in MCA registry.",
    "field": "cin_number",
    "status": "REJECTED"
  }
  ```

---

## 3.5.6 Verification Badges Schema (`verification_badges`)
Both client profile responses (`GET /api/auth/profile/`) and admin client details (`GET /api/auth/admin/users/<id>/`) return a rich, per-credential verification badge breakdown:

```json
{
  "verification_badges": {
    "overall_status": "VERIFIED",
    "is_verified": true,
    "verification_mode": "AUTOMATED_REGISTRY",
    "verified_at": "2026-10-29 15:30",
    "aadhaar": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "Aadhaar: Verified",
      "color": "success",
      "masked_number": "XXXX-XXXX-1012"
    },
    "pan": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "PAN: Verified",
      "color": "success",
      "number": "ABCDE1234F"
    },
    "gstin": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "GSTIN: Verified",
      "color": "success",
      "number": "21AAAAA0000A1Z5"
    },
    "cin": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "CIN: Verified (MCA)",
      "color": "success",
      "number": "U70102DL2018PTC123456",
      "company_name": "PRESTIGE ESTATES PROJECTS LTD",
      "status_code": "ACTIVE"
    },
    "rera": {
      "is_verified": false,
      "status": "REGISTERED",
      "badge": "RERA: Registered (Self-Reported)",
      "color": "info",
      "number": "ORERA/2026/00123"
    }
  }
}
```

> **CIN Badge Statuses**:
> - `CIN: Verified (MCA)` (`status: "VERIFIED"`, `color: "success"`, `is_verified: true`): Verified against MCA / ROC live database.
> - `CIN: Optional (Corporate)` (`status: "NOT_PROVIDED"`, `color: "neutral"`, `is_verified: false`): For commercial roles (`BUILDER`, `SERVICE_PROVIDER`, `BUILDER_AGENT`) where CIN is optional (e.g. Sole Proprietorships/Partnerships).
> - `CIN: Not Applicable` (`status: "NOT_APPLICABLE"`, `color: "neutral"`, `is_verified: false`): For natural persons (`OWNER`, `BUYER`, `CITY_NEST_AGENT`) who do not have a CIN.
> - `CIN: Struck Off (MCA)` (`status: "STRUCK_OFF"`, `color: "danger"`, `is_verified: false`): Company is dissolved, struck off, or inactive in ROC.

> **GSTIN Badge Statuses**:
> - `GSTIN: Verified` (`status: "VERIFIED"`, `color: "success"`, `is_verified: true`): Verified against GSTN registry.
> - `GSTIN: Not Applicable` (`status: "NOT_APPLICABLE"`, `color: "neutral"`, `is_verified: false`): Displayed for `OWNER` and `BUYER` where GSTIN is not required.
> - `GSTIN: Not Provided` (`status: "NOT_PROVIDED"`, `color: "warning"`, `is_verified: false`): Displayed when commercial user has not provided GSTIN.

> **RERA Trust Distinction**:
> - `RERA: Verified` (`color: success`, `is_verified: true`): Given **only** when an Administrator approves the uploaded RERA Certificate PDF.
> - `RERA: Registered (Self-Reported)` (`color: info`, `is_verified: false`): Displayed when a user enters a valid RERA number but certificate has not been authenticated by admin.
> - `RERA: Not Provided` (`color: warning`): Displayed for Builder/Agent profiles missing a RERA registration.

---

## 3.5.6 Regulatory Compliance & Security Guardrails
1. **UIDAI Privacy Standard**: Raw 12-digit Aadhaar numbers are **never** stored in plaintext. Aadhaar is masked as `XXXX-XXXX-1234` immediately upon entry.
2. **Salted Hash Uniqueness**: Duplicate Aadhaar registration across multiple accounts is prevented in $O(1)$ time via `hash_aadhaar()` using a dedicated `AADHAAR_HASH_SALT` SHA-256 hash stored in `Admin.aadhaar_hash`.
3. **CIN Cross-Account Uniqueness**: A CIN number registered to an account cannot be claimed by another distinct organization account.
4. **Anti-Tampering Locks**: Once an account achieves `VERIFIED` status, legal identity fields (`pan_number`, `aadhar_number`, `gst_number`, `cin_number`) are locked against modification in `UpdateProfileSerializer`.
5. **De-Verification Cascade**: If an administrator revokes a user's verification or bans an account, de-verification cascades to `BuilderProfile.is_verified = False`, `ServiceProviderProfile.is_verified = False`, and `ServiceProviderKYC.kyc_status = "pending"`.
6. **RERA Sanity Rules**: Placeholders (`"NA"`, `"NONE"`, `"123"`, `"TEST"`) are rejected by `validate_rera_format()`. Valid RERA numbers must be 5 to 60 alphanumeric characters with standard state delimiters.

---

## 4.1 List Notifications
`GET /api/auth/notifications/`  
Optional query params: `?unread_only=true`, `?page=1`

**Response (`200 OK`)**:
```json
{
  "unread_count": 2,
  "results": [
    {
      "id": 105,
      "type": "PAYMENT_LINK_GENERATED",
      "title": "Payment Link Ready",
      "message": "Your payment link of ₹4999.00 for \"Builder Pro Apex\" is ready. Complete payment to activate your account.",
      "action_url": "https://rzp.io/i/plink_BL1809260001_1726645800",
      "metadata": {
        "amount": 4999.0,
        "payment_link": "https://rzp.io/i/plink_BL1809260001_1726645800",
        "plan_name": "Builder Pro Apex"
      },
      "is_read": false,
      "created_at": "2026-09-18T15:15:00Z"
    }
  ]
}
```

## 4.2 Mark Single Notification Read
`PATCH /api/auth/notifications/<id>/read/`

## 4.3 Mark All Read
`POST /api/auth/notifications/mark-all-read/`

---

# 5. Admin Management APIs

## 5.1 Role Pricing Plans
- `GET /api/auth/admin/role-plans/` - List all role plans
- `POST /api/auth/admin/role-plans/` - Create role plan:
  ```json
  {
    "role": "OWNER",
    "plan_type": "PAID",
    "amount": "1499.00",
    "currency": "INR",
    "duration_days": 30,
    "trial_days": 0,
    "is_active": true
  }
  ```
- `PATCH /api/auth/admin/role-plans/<id>/` - Update plan amount or status

## 5.2 User Verification & Rejection
`POST /api/auth/admin/users/<user_id>/verification/`  
*(alias `/api/auth/admin/users/<user_id>/verify/`)*

### Verify Action
```json
{
  "action": "verify"
}
```

### Reject Action
```json
{
  "action": "reject",
  "reason": "Document verification failed: PAN card details mismatch"
}
```

## 5.3 Admin Manage Clients: Users List & User Details
- **List All Users / Clients**: `GET /api/auth/admin/users/`  
  Optional query parameters: `?page=1&page_size=10&role=SERVICE_PROVIDER&status=active&search=Dinesh`
- **Get User Profile & KYC**: `GET /api/auth/admin/users/<user_id>/`

### Returned User Object & Plan Details:
Every user object in the list and detail endpoints returns full subscription, plan amount, and KYC information:
```json
{
  "id": 6,
  "user_id": "SP1709260003",
  "userId": "SP1709260003",
  "name": "Dinesh Kumar",
  "mobile": "2121212121",
  "email": "dinesh@gmail.com",
  "role": "Service Provider",
  "role_code": "SERVICE_PROVIDER",
  "status": "Active",
  "account_status": "Active",
  "verification_status": "VERIFIED",
  "subscriptionPlan": "Service Provider Premium",
  "subscription_plan": "Service Provider Premium",
  "plan_name": "Service Provider Premium",
  "planName": "Service Provider Premium",
  "plan_type": "PAID",
  "planType": "PAID",
  "plan_amount": 2999.0,
  "planAmount": 2999.0,
  "plan_price": 2999.0,
  "planPrice": 2999.0,
  "amount": 2999.0,
  "price": 2999.0,
  "currency": "INR",
  "plan_id": 3,
  "planId": 3,
  "plan_duration": 90,
  "planDuration": 90,
  "planExpiry": "2026-10-17",
  "selected_plan": {
    "id": 3,
    "name": "Service Provider Premium",
    "price": "2999.00",
    "currency": "INR",
    "duration_days": 90
  },
  "payment_status": "PENDING",
  "paymentStatus": "PENDING",
  "payment_link": "https://rzp.io/i/plink_SP1709260003_1726645800",
  "paymentLink": "https://rzp.io/i/plink_SP1709260003_1726645800",
  "payment_link_id": "plink_SP1709260003_1726645800",
  "has_payment_link": true,
  "hasPaymentLink": true,
  "cin_number": "U70102DL2018PTC123456",
  "cinNumber": "U70102DL2018PTC123456",
  "is_cin_verified": true,
  "verification_badges": {
    "overall_status": "VERIFIED",
    "is_verified": true,
    "verification_mode": "AUTOMATED_REGISTRY",
    "verified_at": "2026-10-29 15:30",
    "aadhaar": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "Aadhaar: Verified",
      "color": "success",
      "masked_number": "XXXX-XXXX-1012"
    },
    "pan": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "PAN: Verified",
      "color": "success",
      "number": "ABCDE1234F"
    },
    "gstin": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "GSTIN: Verified",
      "color": "success",
      "number": "21AAAAA0000A1Z5"
    },
    "cin": {
      "is_verified": true,
      "status": "VERIFIED",
      "badge": "CIN: Verified (MCA)",
      "color": "success",
      "number": "U70102DL2018PTC123456"
    }
  },
  "pan_card_url": "http://127.0.0.1:8000/media/user_documents/service_provider/SP1709260003/pan.png",
  "panCard": "http://127.0.0.1:8000/media/user_documents/service_provider/SP1709260003/pan.png",
  "aadhar_card_url": "http://127.0.0.1:8000/media/user_documents/service_provider/SP1709260003/aadhar.png",
  "aadharCard": "http://127.0.0.1:8000/media/user_documents/service_provider/SP1709260003/aadhar.png",
  "activity_summary": {
    "listings": {
      "total": 4,
      "active": 3,
      "pending": 1,
      "sold_rented": 0,
      "builder_projects": 0,
      "service_listings": 0,
      "active_service_listings": 0
    },
    "advertising": {
      "total_campaigns": 1,
      "active_campaigns": 1,
      "queued_campaigns": 0,
      "expired_campaigns": 0,
      "total_impressions": 5200,
      "total_clicks": 340,
      "total_spend": 2999.0
    },
    "interactions": {
      "inquiries_received": 14,
      "unique_inquirers": 9,
      "chat_threads_received": 5,
      "unique_chat_buyers": 4,
      "site_visits_received": 3,
      "wishlist_saves": 7,
      "contact_reveals_received": 3,
      "service_bookings_received": 0,
      "unique_buyers_interacted": 9,
      "inquiries_submitted": 0,
      "chat_threads_initiated": 0,
      "unique_sellers_contacted": 0,
      "contacts_unlocked": 0,
      "service_bookings_made": 0,
      "properties_wishlisted": 0,
      "unique_users_interacted": 11
    }
  },
  "total_listings": 4,
  "active_listings": 3,
  "pending_listings": 1,
  "sold_rented_listings": 0,
  "total_banner_campaigns": 1,
  "active_banner_campaigns": 1,
  "total_ad_impressions": 5200,
  "total_ad_clicks": 340,
  "total_ad_spend": 2999.0,
  "total_inquiries_received": 14,
  "unique_inquirers": 9,
  "total_chats_received": 5,
  "unique_chat_buyers": 4,
  "contact_reveals_received": 3,
  "service_bookings_received": 0,
  "unique_buyers_interacted": 9,
  "inquiries_submitted": 0,
  "chat_threads_initiated": 0,
  "unique_sellers_contacted": 0,
  "contacts_unlocked": 0,
  "service_bookings_made": 0,
  "unique_users_interacted": 11
}
```

### 5.3.3 User Activity, Advertising & Engagement Intelligence (Admin-Only)
`GET /api/auth/admin/users/` and `GET /api/auth/admin/users/<user_id>/` automatically include real-time engagement intelligence for each user:

| Field | Type | Description |
| :--- | :--- | :--- |
| `total_listings` | integer | Total property listings posted by user |
| `active_listings` | integer | Active & approved live property listings |
| `pending_listings` | integer | Property listings awaiting admin moderation |
| `builder_projects_count` | integer | Total builder projects posted (for builders) |
| `service_listings_count` | integer | Total service listings posted (for service providers) |
| `total_banner_campaigns` | integer | Total banner ad campaigns ("Advertise with us") |
| `active_banner_campaigns` | integer | Active campaigns running in the top slots |
| `total_ad_impressions` | integer | Total impressions generated across all campaigns |
| `total_ad_clicks` | integer | Total click-throughs generated by ad campaigns |
| `total_ad_spend` | float | Total advertising revenue contributed by user |
| `total_inquiries_received`| integer | Inquiries/leads received from buyers on their listings |
| `unique_inquirers` | integer | Number of distinct buyers who submitted an inquiry |
| `total_chats_received` | integer | Property chat conversation threads with buyers |
| `unique_chat_buyers` | integer | Distinct buyers who chatted with this seller |
| `contact_reveals_received`| integer | Number of times buyers unlocked this seller's contact details |
| `service_bookings_received`| integer | Bookings received by service provider |
| `unique_buyers_interacted`| integer | De-duplicated count of buyers who interacted with this seller |
| `inquiries_submitted` | integer | Inquiries submitted by this user as a buyer |
| `chat_threads_initiated`| integer | Chat threads initiated by this user with sellers |
| `unique_sellers_contacted`| integer | De-duplicated count of sellers/listers contacted by this user |
| `contacts_unlocked` | integer | Number of seller contacts unlocked by this user |
| `service_bookings_made` | integer | Number of service orders booked by this user |
| `unique_users_interacted`| integer | Total de-duplicated counterparties interacted with across both buying and selling |
| `activity_summary` | object | Nested breakdown of `listings`, `advertising`, and `interactions` |


### 5.3.4 Individual Created Items & Per-Item Interactions Breakdown (Admin-Only)

Allows Platform Admins to view every individual item created by a user along with exact per-item customer engagement and interaction metrics. **Outputs are role-tailored so each role only displays its relevant items without polluting irrelevant empty sections**:

| Role | Items Shown | Description |
| :--- | :--- | :--- |
| **`OWNER`** | `property_listings`, `banner_campaigns` | Resale/rental property listings and promotional ad banners |
| **`BUILDER`** | `builder_projects`, `banner_campaigns` | Master real estate projects (+ direct unit listings if any) and ad banners |
| **`BUILDER_AGENT`** | `tagged_projects`, `property_listings`, `banner_campaigns` | Master developer projects the agent is tagged to (with unit count & approval status), standalone & project unit listings, and ad banners |
| **`SERVICE_PROVIDER`** | `service_listings`, `banner_campaigns` | Provider service listings (+ customer bookings & completed bookings) and ad banners |

#### Endpoints
- **Dedicated Itemized Endpoint**: `GET /api/auth/admin/users/<user_id>/items/`  
  *(Aliases: `/api/auth/admin/users/<user_id>/activity-breakdown/`, `/api/auth/admin/users/<user_id>/portfolio/`)*
- **User Detail Integration**: `GET /api/auth/admin/users/<user_id>/` automatically includes `"created_items"` (role-tailored) and `"created_items_summary"`.
- **Bulk List Integration**: `GET /api/auth/admin/users/?include_items=true` batches itemized data for all users on the current page with zero N+1 queries.

#### Query Parameters (`GET /api/auth/admin/users/<user_id>/items/`)
| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `item_type` | string | `all` | Filter by category: `all`, `listings`, `ads`, `services`, `projects`, `tagged_projects` |
| `search` | string | `""` | Search text within item titles, IDs, cities, or localities |
| `include_all_keys` | boolean | `false` | If `true`, returns all 5 item keys regardless of user role |

#### Response Examples (`200 OK`)

##### Example 1: Owner (`role="OWNER"`)
```json
{
  "user_id": "OW0101260001",
  "name": "Biswaranjan Das",
  "role": "OWNER",
  "email": "biswa@example.com",
  "mobile_number": "9876543210",
  "summary": {
    "total_items_created": 3,
    "total_listings": 2,
    "total_banner_campaigns": 1,
    "total_interactions_received": 14,
    "unique_counterparties_count": 5
  },
  "property_listings": [
    {
      "item_type": "property_listing",
      "id": 42,
      "listing_id": "LST0101260001",
      "title": "3 BHK Luxury Apartment in Patia",
      "listing_type": "Sale",
      "property_type": "Flat",
      "city": "Bhubaneswar",
      "locality": "Patia",
      "full_address": "Plot 101, Near Silicon Institute, Patia",
      "price": 8500000.0,
      "price_unit": "",
      "status": "approved",
      "moderation_status": "approved",
      "availability_status": "available",
      "verification_status": "verified",
      "is_active": true,
      "views_count": 215,
      "created_at": "2026-02-10T14:30:00Z",
      "interactions": {
        "inquiries_count": 4,
        "leads_count": 4,
        "site_visits_count": 2,
        "chats_count": 3,
        "contact_reveals_count": 2,
        "wishlist_saves": 5,
        "unique_buyers_count": 4,
        "total_interactions": 14,
        "recent_interactions": [
          {
            "interaction_id": "inq_12",
            "type": "inquiry",
            "subtype": "VISIT",
            "name": "Amit Sharma",
            "contact": "9937000001",
            "status": "new",
            "created_at": "2026-02-12T10:00:00Z"
          }
        ]
      }
    }
  ],
  "banner_campaigns": [
    {
      "item_type": "banner_campaign",
      "id": 10,
      "title": "Exclusive Festive Launch Offer",
      "placement": "homepage_hero",
      "banner_plan": "PREMIUM",
      "target_city": "Bhubaneswar",
      "target_locality": "Patia",
      "queue_status": "ACTIVE",
      "is_active": true,
      "start_date": "2026-02-01",
      "end_date": "2026-03-01",
      "spend": 4999.0,
      "created_at": "2026-01-30T10:00:00Z",
      "interactions": {
        "impressions_count": 1540,
        "views_count": 1540,
        "clicks_count": 123,
        "ctr_percentage": 7.99,
        "total_interactions": 1663
      }
    }
  ]
}
```

##### Example 2: Builder Agent (`role="BUILDER_AGENT"`)
```json
{
  "user_id": "BA0101260001",
  "name": "Pradeep Jena",
  "role": "BUILDER_AGENT",
  "email": "pradeep@agent.com",
  "mobile_number": "9876543299",
  "summary": {
    "total_items_created": 3,
    "total_listings": 2,
    "total_tagged_projects": 1,
    "total_banner_campaigns": 0,
    "total_interactions_received": 11,
    "unique_counterparties_count": 4
  },
  "tagged_projects": [
    {
      "item_type": "tagged_project",
      "project_id": "PRJ0101260001",
      "project_name": "Apex Heights",
      "developer_name": "Apex Developers Pvt Ltd",
      "city": "Bhubaneswar",
      "locality": "Khandagiri",
      "is_rera_approved": true,
      "is_active": true,
      "my_units_count": 1,
      "my_units": [
        {
          "listing_id": "LST0101260005",
          "title": "3 BHK Luxury Suite in Apex Heights",
          "bhk": "3 BHK",
          "price": 7500000.0,
          "builder_approval_status": "approved",
          "moderation_status": "approved",
          "is_active": true,
          "interactions": {
            "inquiries_count": 4,
            "chats_count": 2,
            "contact_reveals_count": 1,
            "wishlist_saves": 3,
            "unique_buyers_count": 3,
            "total_interactions": 10
          }
        }
      ],
      "total_agent_units_interactions": 10
    }
  ],
  "property_listings": [
    {
      "item_type": "property_listing",
      "listing_id": "LST0101260005",
      "title": "3 BHK Luxury Suite in Apex Heights",
      "is_project_unit": true,
      "tagged_project_id": "PRJ0101260001",
      "tagged_project_name": "Apex Heights",
      "builder_approval_status": "approved",
      "interactions": { ... }
    }
  ],
  "banner_campaigns": []
}
```


## 5.4 Admin Manage Clients: Payment Details & Generate Payment Link

In the Admin Client Management table action menu (alongside **View Profile** and **Update Profile**), the **Generate Payment** action allows admins to view the client's pre-selected plan and issue a Razorpay Payment Link.

| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/admin/users/<user_id>/payment-details/` | Admin Only | Retrieve client's selected plan details, price, duration, quotas, and existing payment link |
| `POST` | `/api/auth/admin/users/<user_id>/generate-payment/` | Admin Only | Generate Razorpay Payment Link, notify client via In-App notification, and store link on profile |

*(Both endpoints are also accessible via `/api/admin/users/<user_id>/payment-details/` and `/api/admin/users/<user_id>/generate-payment/`).*

### 5.3.1 Get Client Payment Details
`GET /api/auth/admin/users/<user_id>/payment-details/`

**Response (`200 OK`)**:
```json
{
  "user_id": "BL1809260001",
  "userId": "BL1809260001",
  "name": "Apex Builders",
  "mobile": "9000000077",
  "mobile_number": "9000000077",
  "email": "apex@example.com",
  "role": "BUILDER",
  "verification_status": "PENDING",
  "payment_status": "PENDING",
  "payment_link": "",
  "payment_link_id": "",
  "has_payment_link": false,
  "amount": 4999.0,
  "currency": "INR",
  "selected_plan": {
    "id": 4,
    "name": "Builder Pro Apex",
    "planName": "Builder Pro Apex",
    "price": "4999.00",
    "currency": "INR",
    "billingCycle": "Monthly",
    "duration_days": 30,
    "maxListings": 50,
    "contactReveals": 100
  }
}
```

### 5.3.2 Generate Payment Link for Client
`POST /api/auth/admin/users/<user_id>/generate-payment/`

**Request Body (Optional)**:
```json
{
  "plan_id": 4,
  "custom_amount": 4999.00,
  "description": "CityNest Builder Pro Subscription"
}
```
*Note: If `plan_id` and `custom_amount` are omitted, the endpoint automatically uses the plan selected by the user during registration.*

**Response (`201 Created`)**:
```json
{
  "message": "Payment link generated successfully for \"Apex Builders\".",
  "user_id": "BL1809260001",
  "client_name": "Apex Builders",
  "payment_link": "https://rzp.io/rzp/7YFirKP9",
  "payment_link_id": "plink_TdnRqzVrjwOHeO",
  "paymentLink": "https://rzp.io/rzp/7YFirKP9",
  "paymentLinkId": "plink_TdnRqzVrjwOHeO",
  "amount": 4999.0,
  "amount_paise": 499900,
  "currency": "INR",
  "status": "created",
  "plan_name": "Builder Pro Apex"
}
```

**Side-effects**:
1. Automatically records the `payment_link`, `payment_link_id`, and `payment_link_created_at` on the `Admin` and `UserSubscription` records.
2. Dispatches an In-App Notification (title: *"New Subscription Plan Assigned"* for existing verified users or *"Payment Link Generated"* for newly verified profiles), as well as Celery background FCM push and webhook dispatches.
3. User profile (`GET /api/auth/profile/`), `/api/subscriptions/my/`, and `/api/subscriptions/plans/available/` immediately return the new plan under `current_plan`, `planName`, and `pending_plan` with `has_pending_payment_link: true` and the direct checkout URL, while preserving previous active subscription records until payment completion.

### 5.3.3 Synchronize Payment Status (Automatic & On-Demand Reconciler)
`GET` or `POST` `/api/admin/users/<user_id>/sync-payment/` (Admin)  
`GET` or `POST` `/api/auth/sync-payment/` (User Self-Service)

**Purpose**:
When clients complete payment on Razorpay's hosted payment link page, local development or delayed webhooks might leave their status pending. This endpoint queries Razorpay's API in real time (`client.payment_link.fetch`) and reconciles their account.

> [!NOTE]
> **Automatic On-Read Reconciliation**:
> Even without calling this endpoint directly, the backend automatically reconciles pending payment links whenever:
> - The user profile is fetched (`GET /api/auth/profile/` or `/api/admin/profile/`).
> - The admin views the user details (`GET /api/admin/users/<user_id>/`).
> - The user checks posting eligibility (`GET /api/listings/eligibility/`).
> - The user requests their subscription status (`GET /api/subscriptions/my-subscription/`).

**Response (`200 OK`)**:
```json
{
  "message": "Payment status synchronized successfully.",
  "is_paid": true,
  "payment_status": "PAID",
  "has_pending_payment_link": false,
  "user": {
    "id": 5,
    "user_id": "SP1709260002",
    "name": "Sunil Satapathy",
    "role": "Service Provider",
    "payment_status": "PAID",
    "paymentStatus": "PAID",
    "payment_link": "",
    "paymentLink": "",
    "payment_link_id": "",
    "paymentLinkId": "",
    "has_pending_payment_link": false,
    "hasPendingPaymentLink": false,
    "plan_type": "PAID",
    "plan": "Pro Plumber",
    "planName": "Pro Plumber",
    "subscriptionPlan": "Pro Plumber Plan",
    "planExpiry": "2026-10-23",
    "planDuration": 30,
    "joinDate": "September 2026"
  }
}
```

---

# 6. City Nest Field Agent Management

City Nest Field Agents (`CITY_NEST_AGENT`) handle on-site property verifications, inspections, and customer relations. They are created and onboarded exclusively by administrators.

## 6.1 Onboard / Create Agent
`POST /api/auth/admin/city-nest-agents/`  
**Content-Type**: `multipart/form-data`

```json
{
  "full_name": "Rakesh Mohanty",
  "mobile_number": "9876543210",
  "email": "rakesh@gmail.com",
  "password": "StrongPass123",
  "pan_number": "ABCDE1234F",
  "aadhar_number": "123456789012",
  "gst_number": "22AAAAA0000A1Z5",
  "license_number": "LIC12345",
  "date_of_joining": "15/08/2024",
  "job_type": "Full-time",
  "bio": "Senior field specialist handling residential properties in Central Zone.",
  "pan_card": "<file>",
  "aadhar_card": "<file>",
  "gst_certificate": "<file>",
  "professional_license": "<file>"
}
```

## 6.2 Update Agent Profile
`PATCH /api/auth/admin/city-nest-agents/<user_id>/`

### Accepted Field Aliases
| Field | Accepted Aliases | Format | Description |
| :--- | :--- | :--- | :--- |
| **Name** | `name`, `fullName` | String | Agent's full legal name |
| **Email** | `email` | Email String | Validated unique against all accounts |
| **Mobile** | `mobile`, `mobile_number` | 10–15 digits | Validated unique against all accounts |
| **Date of Joining** | `date_of_joining`, `doj`, `dateOfJoining`, `dob` | `dd/mm/yyyy` or `YYYY-MM-DD` | Replaced Date of Birth; flexible parsing |
| **Job Type** | `job_type`, `jobType` | String | Values: `"Full-time"`, `"Part-time"`, `"FULL_TIME"`, `"PART_TIME"` |
| **Bio** | `bio`, `notes` | Text | Agent summary and notes |

### Response (`200 OK`)
```json
{
  "message": "Field Agent updated successfully",
  "user": {
    "id": 12,
    "user_id": "CNA1109260001",
    "agentId": "CNA1109260001",
    "name": "Rakesh Mohanty",
    "email": "rakesh@gmail.com",
    "mobile_number": "9876543210",
    "role": "Field Agent",
    "date_of_joining": "2024-08-15",
    "date_of_joining_display": "15/08/2024",
    "job_type": "FULL_TIME",
    "job_type_display": "Full-time",
    "bio": "Senior field specialist handling residential properties in Central Zone.",
    "is_active": true
  }
}
```

## 6.3 Dedicated Agent Profile Image Upload & Removal

### Upload / Replace Profile Image
`POST /api/auth/admin/city-nest-agents/<user_id>/profile-image/`  
**Content-Type**: `multipart/form-data`  
Accepted keys: `profile_image`, `profileImage`, `avatar`, `image`, `file`.

**Response (`200 OK`)**:
```json
{
  "message": "Profile image uploaded successfully.",
  "profile_image_url": "http://localhost:8000/media/profile_images/city_nest_agent/CNA1109260001/avatar.jpg",
  "profileImage": "http://localhost:8000/media/profile_images/city_nest_agent/CNA1109260001/avatar.jpg"
}
```

### Remove Profile Image
`DELETE /api/auth/admin/city-nest-agents/<user_id>/profile-image/`  
**Response (`200 OK`)**:
```json
{
  "message": "Profile image removed successfully."
}
```

## 6.4 Delete Agent Account (Audit Log)
`DELETE /api/auth/admin/city-nest-agents/<user_id>/`

Permanently removes the agent record from the active roster while preserving an audit trail in `AgentDeletionLog`.

```json
{
  "reason": "Resigned / left company",
  "notes": "Relocated to another city, handover completed successfully."
}
```
*Note: No confirmation string like `{"confirm": "DELETE"}` is required.*

**Response (`200 OK`)**:
```json
{
  "message": "Agent \"Rakesh Mohanty\" deleted successfully!",
  "detail": "Agent deleted successfully.",
  "deleted_agent": {
    "user_id": "CNA1109260001",
    "name": "Rakesh Mohanty",
    "reason": "Resigned / left company",
    "notes": "Relocated to another city, handover completed successfully."
  }
}
```

## 6.5 Toggle Status & Reset Password
- **Toggle Status**: `POST /api/auth/admin/city-nest-agents/<user_id>/toggle-status/`
- **Set / Reset Password**: `POST /api/auth/admin/city-nest-agents/<user_id>/set-password/`
  ```json
  {
    "new_password": "NewAgentSecretPassword123!"
  }
  ```

## 6.6 KYC Documents Upload
- **Admin Upload**: `POST /api/auth/admin/city-nest-agents/<user_id>/documents/`
- **Agent Self-Upload**: `POST /api/auth/city-nest-agent/documents/`  
  Accepts any of: `gst_certificate`, `pan_card`, `aadhar_card`, `professional_license`.

---

# 7. Signals, Lifecycle Hooks & Notifications

1. **Client Registration Signal (`post_save` on `Admin`)**:
   - Free users: Welcome notification sent.
   - Paid users: Order creation notification sent; admin notified of pending verification.
2. **Payment Link Generation**:
   - Admin generates Razorpay payment link.
   - System dispatches `PAYMENT_LINK_GENERATED` in-app notification to client with direct checkout URL.
3. **Payment Completion Signal (`Payments/signals.py`)**:
   - Verifies invoice/subscription fulfillment.
   - Updates `user.is_active = True` and activates `UserSubscription`.
4. **Agent Deletion Signal (`AgentDeletionLog`)**:
   - Creates permanent audit record with `reason`, `notes`, `deleted_by`, and `deleted_at`.
   - Triggers `agent_account_deleted` webhook.
