# Agent Commission & Revenue API Documentation

The **`AgentCommission`** app provides the financial ledger and calculation engine for property deal brokerages, agent commission splits, payout disbursements, agent earnings portal, platform revenue analytics, and admin commission rule management (**Global Rules** & **Agent-Specific Rules**).

---

## 🚀 Base URL
`/api/commission/`

---

## 📑 Summary of Endpoints

| Method | Endpoint | Access / Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/rules/` | Authenticated | List commission rules (Filters: `?scope=global`, `?scope=agent`, `?search=...`) |
| `POST` | `/rules/` | Admin Only | Create Global Rule or Agent Rule (supports both camelCase & snake_case) |
| `GET` | `/rules/<id_or_rule_id>/` | Authenticated | Retrieve rule by integer ID or string `rule_id` (e.g. `GR001`, `AR001`) |
| `PATCH` | `/rules/<id_or_rule_id>/` | Admin Only | Update rule parameters, status, or split rates |
| `DELETE` | `/rules/<id_or_rule_id>/` | Admin Only | Delete commission rule |
| `GET` | `/agents/` | Authenticated | List active agents for the "Select Agent" dropdown |
| `GET` | `/summary/` | Authenticated | KPI cards (Global Rules count, Agent Rules count, Total Commission) |
| `GET` | `/reports/` | Authenticated | Inspection & deal commission report grouped by agent with date/agent filters |
| `GET` | `/brokerage-configs/` | Authenticated | List all global brokerage category configurations |
| `POST` | `/brokerage-configs/` | Admin Only | Create/Configure brokerage rates and platform fees |
| `PATCH` | `/brokerage-configs/<id>/` | Admin Only | Update brokerage rate, cap, or status |
| `POST` | `/deals/calculate-preview/` | Authenticated | Real-time preview of commission, agent payout & platform revenue |
| `GET` | `/deals/` | Agent, Admin | List deal transactions (Role-filtered: Agent sees own deals, Admin sees all) |
| `POST` | `/deals/` | Agent, Admin | Log a closed deal transaction (auto generates `COMddmmyyXXXX` & invoice) |
| `GET` | `/deals/<deal_id>/` | Agent, Admin | Retrieve deal details and financial breakdown |
| `PATCH` | `/deals/<deal_id>/` | Admin Only | Approve or update deal status (*pending, approved, paid, cancelled*) |
| `GET` | `/payouts/` | Agent, Admin | List payout disbursement records |
| `POST` | `/payouts/` | Admin Only | Issue and record a payout disbursement to an agent |
| `POST` | `/payouts/<pk>/reverse/` | Admin Only | Reverse a failed or erroneous payout disbursement, restoring deal balances |
| `GET` | `/agent/banking-profile/` | Agent / Admin | Retrieve payout bank account details and UPI ID for disbursements |
| `PUT` | `/agent/banking-profile/` | Agent / Admin | Update bank account details, IFSC code, and settlement UPI ID |
| `GET` | `/agent/my-earnings/` | Agent Only | Logged-in agent earnings summary (Sales volume, Paid vs Pending) |
| `GET` | `/revenue/summary/` | Admin Only | Platform high-level revenue overview & category breakdown |

---

## 1. Commission Rules (Admin Panel: Agent Management → Agent Commission)

### 1.1 Create Global Commission Rule
Creates a baseline commission rule that applies globally to all agents unless overridden.

`POST /api/commission/rules/`
**Headers:** `Authorization: Bearer <admin_token>`

**Percentage-based Rule Body:**
```json
{
  "commissionType": "percent",
  "percent": 12.5,
  "effectiveFrom": "01/01/2026",
  "effectiveTo": null,
  "isActive": true
}
```

**Fixed Amount Rule Body:**
```json
{
  "commissionType": "fixed",
  "fixedAmount": 500.0,
  "effectiveFrom": "15/03/2026",
  "effectiveTo": "31/12/2026",
  "isActive": true
}
```

**Response (`201 Created`):**
```json
{
  "id": 1,
  "ruleId": "GR001",
  "rule_id": "GR001",
  "scope": "global",
  "name": "Global Rule (12.5%)",
  "commissionType": "percent",
  "commission_type": "percent",
  "percent": 12.5,
  "fixedAmount": null,
  "fixed_amount": null,
  "effectiveFrom": "01/01/2026",
  "effectiveTo": null,
  "isActive": true,
  "agentId": null,
  "agentName": null,
  "category": "Residential Sale",
  "createdAt": "01/01/2026, 10:30"
}
```

---

### 1.2 Create Agent-Specific Commission Rule
Overrides global commission rules for a designated agent.

`POST /api/commission/rules/`
**Headers:** `Authorization: Bearer <admin_token>`

**Body:**
```json
{
  "agentId": "CNA0809260002",
  "commissionType": "percent",
  "percent": 15.0,
  "effectiveFrom": "01/02/2026",
  "effectiveTo": null,
  "isActive": true
}
```

**Response (`201 Created`):**
```json
{
  "id": 2,
  "ruleId": "AR001",
  "rule_id": "AR001",
  "scope": "agent",
  "name": "Agent Rule - Rahul Agent (15.0%)",
  "agentId": "CNA0809260002",
  "agentName": "Rahul Agent",
  "commissionType": "percent",
  "commission_type": "percent",
  "percent": 15.0,
  "fixedAmount": null,
  "effectiveFrom": "01/02/2026",
  "effectiveTo": null,
  "isActive": true,
  "category": "Residential Sale",
  "createdAt": "01/02/2026, 09:15"
}
```

---

### 1.3 List Commission Rules (with Scope Filtering & Search)

`GET /api/commission/rules/`
- Filter Global Rules: `GET /api/commission/rules/?scope=global`
- Filter Agent Rules: `GET /api/commission/rules/?scope=agent`
- Text Search: `GET /api/commission/rules/?search=Rahul`

**Response (`200 OK`):**
```json
[
  {
    "id": 1,
    "ruleId": "GR001",
    "scope": "global",
    "commissionType": "percent",
    "percent": 12.5,
    "fixedAmount": null,
    "effectiveFrom": "01/01/2026",
    "effectiveTo": null,
    "isActive": true,
    "createdAt": "01/01/2026, 10:30"
  },
  {
    "id": 2,
    "ruleId": "AR001",
    "scope": "agent",
    "agentId": "CNA0809260002",
    "agentName": "Rahul Agent",
    "commissionType": "percent",
    "percent": 15.0,
    "fixedAmount": null,
    "effectiveFrom": "01/02/2026",
    "effectiveTo": null,
    "isActive": true,
    "createdAt": "01/02/2026, 09:15"
  }
]
```

---

### 1.4 Update Commission Rule

`PATCH /api/commission/rules/<id_or_ruleId>/`
**Headers:** `Authorization: Bearer <admin_token>`

**Body:**
```json
{
  "percent": 14.0,
  "isActive": false
}
```

**Response (`200 OK`):**
```json
{
  "id": 1,
  "ruleId": "GR001",
  "percent": 14.0,
  "isActive": false
}
```

---

### 1.5 Delete Commission Rule

`DELETE /api/commission/rules/<id_or_ruleId>/`
**Headers:** `Authorization: Bearer <admin_token>`
**Response (`200 OK`):**
```json
{
  "message": "Commission rule deleted successfully."
}
```

---

## 2. Dropdowns & Summary Analytics

### 2.1 Agents Dropdown
Returns all active agents (`CITY_NEST_AGENT`, `AGENT_BROKER`) for the "Select Agent" dropdown.

`GET /api/commission/agents/`
**Response (`200 OK`):**
```json
[
  {
    "id": 7,
    "user_id": "CNA0809260002",
    "name": "Rahul Agent",
    "email": "rahul.agent@citynest.com",
    "mobile_number": "9876543210",
    "phone_number": "9876543210",
    "role": "CITY_NEST_AGENT"
  }
]
```

---

### 2.2 Top KPI Summary Cards
Supplies counts and stats for the 3 top KPI cards:

`GET /api/commission/summary/`
**Response (`200 OK`):**
```json
{
  "global_rules_count": 2,
  "agent_rules_count": 6,
  "active_rules_count": 8,
  "total_commission": 490000.0
}
```

---

### 2.3 Commission Reports (Tab 3 in Admin UI)
Filters completed inspections / deals by date range and agent.

`GET /api/commission/reports/?fromDate=2026-01-01&toDate=2026-12-31`
**Response (`200 OK`):**
```json
{
  "summary": {
    "total_inspections": 3,
    "total_amount": 24500000.0,
    "total_commission": 490000.0
  },
  "results": [
    {
      "agentId": "CNA0809260002",
      "agentName": "Rahul Agent",
      "completedInspections": 2,
      "totalAmount": 16000000.0,
      "totalCommission": 320000.0,
      "agentPayout": 240000.0
    }
  ]
}
```

---

## 3. Real-Time Split Preview

`POST /api/commission/deals/calculate-preview/`
**Headers:** `Authorization: Bearer <token>`
**Body:**
```json
{
  "category": "Residential Sale",
  "deal_value": "8000000.00",
  "agent_id": "CNA0809260002"
}
```

**Response (`200 OK`):**
```json
{
  "category": "Residential Sale",
  "deal_value": "8000000.00",
  "commission_rate_applied": "2.00",
  "total_commission": "160000.00",
  "agent_split_percentage": "75.00",
  "agent_payout": "120000.00",
  "platform_split_percentage": "25.00",
  "platform_revenue": "40000.00"
}
```

---

## 4. Deal Ledger & Transactions

### 4.1 Create Commission Deal
Supports both camelCase and snake_case payloads. If `totalCommission` or `commissionRate` is omitted, the engine automatically calculates splits using active `CommissionRule` / `BrokerageConfig` matching the agent, category, and deal value (respecting minimum deal value and max cap amount).

`POST /api/commission/deals/`
**Headers:** `Authorization: Bearer <admin_or_agent_token>`
**Body:**
```json
{
  "agentId": "CNA0809260002",
  "category": "Residential Sale",
  "propertyTitle": "Luxury 3BHK Apartment",
  "clientName": "Suresh Patel",
  "clientMobile": "9876543210",
  "dealValue": 10000000.0,
  "dealDate": "22/09/2026"
}
```

**Response (`201 Created`):**
```json
{
  "id": 14,
  "dealId": "COM2209260004",
  "agentId": "CNA0809260002",
  "agentName": "Rahul Agent",
  "propertyTitle": "Luxury 3BHK Apartment",
  "dealValue": 10000000.0,
  "commissionRate": 2.0,
  "totalCommission": 50000.0,
  "agentPayout": 35000.0,
  "platformRevenue": 15000.0,
  "status": "pending",
  "invoiceNumber": "INV-COM2209260004"
}
```

---

## 5. Agent Payouts & Disbursements

### 5.1 List / Create Payouts
`GET /api/commission/payouts/`  
`POST /api/commission/payouts/`  
**Headers:** `Authorization: Bearer <admin_token>`

**Body:**
```json
{
  "agent": 7,
  "deals": [14],
  "amount": 35000.00,
  "payment_method": "bank_transfer",
  "status": "processing",
  "remarks": "September Commission Payout"
}
```

### 5.2 Update Payout Status (Mark Completed)
When a payout's status is updated to `completed`, the system **automatically transitions all associated deals to `paid` status** and adjusts the agent's pending vs paid balances.

`PATCH /api/commission/payouts/<payout_id_or_id>/`
**Headers:** `Authorization: Bearer <admin_token>`

**Body:**
```json
{
  "status": "completed",
  "transaction_reference": "UTR220926998877"
}
```

### 5.3 Payout Creation with TDS & Beneficiary Banking / UPI
`POST /api/commission/payouts/`
Supports automatic TDS (Tax Deducted at Source) calculation, gross/net splits, and agent beneficiary banking/UPI details:

```json
{
  "agentId": "CNA0809260002",
  "deals": [14],
  "paymentMethod": "bank_transfer",
  "tdsPercentage": 5.0,
  "beneficiaryName": "Rahul Sharma",
  "bankAccountNumber": "9876543210001",
  "bankIfsc": "HDFC0001234",
  "bankName": "HDFC Bank",
  "upiId": "rahul@okhdfcbank",
  "remarks": "September Commission Payout"
}
```

**Auto Calculation Behavior:**
- If `amount` / `gross_amount` is not provided, it automatically sums `agent_payout` from the attached deals.
- Computes `tds_amount = (gross_amount * tds_percentage) / 100` (defaults to 5.0% under Section 194H of Indian Income Tax Act).
- Computes `net_amount = gross_amount - tds_amount`.
- **Safeguards:** Rejects any deal that is already `paid` or not yet `approved`. Rejects cancellation of deals that are already marked `paid`.

---

## 6. Deals Ledger Export & Deal Invoice

### 6.1 CSV Ledger Export
`GET /api/commission/deals/export/`  
**Headers:** `Authorization: Bearer <token>`  
**Query Parameters:**
- `search`: Filter by Deal ID, Invoice #, Client Name/Mobile, Property Title, Agent Name/ID
- `status`: Filter by deal status (`pending`, `approved`, `paid`, `cancelled`)
- `category`: Filter by category (`Residential Sale`, `Commercial Rent`, etc.)
- `fromDate`, `toDate`: Date range filter (`YYYY-MM-DD` or `DD/MM/YYYY`)

Returns a downloadable CSV file attachment (`commission_deals_ledger.csv`) containing complete ledger rows.

### 6.2 Formatted Deal Invoice
`GET /api/commission/deals/<deal_id>/invoice/`  
**Headers:** `Authorization: Bearer <token>`  

**Response (`200 OK`):**
```json
{
  "invoiceNumber": "INV-COM2209260004",
  "dealId": "COM2209260004",
  "issueDate": "22/09/2026",
  "dealStatus": "approved",
  "agent": {
    "agentId": "CNA0809260002",
    "name": "Rahul Agent",
    "email": "rahul@citynest.in",
    "phone": "9876543210"
  },
  "client": {
    "name": "Suresh Patel",
    "mobile": "9876543210"
  },
  "property": {
    "title": "Luxury 3BHK Apartment",
    "listingId": "PROP12345",
    "category": "Residential Sale"
  },
  "financials": {
    "dealValue": 10000000.0,
    "commissionRate": 2.0,
    "totalCommission": 200000.0,
    "platformRevenue": 60000.0,
    "agentGrossPayout": 140000.0,
    "estimatedTdsRate": "5%",
    "estimatedTdsAmount": 7000.0,
    "estimatedNetPayout": 133000.0
  },
  "company": {
    "name": "CityNest RealTech Private Limited",
    "gstin": "21AABCC1234F1Z5",
    "supportEmail": "support@citynest.in"
  }
}
```

---

## 7. ⚡ Signals & Automated Notifications

The app includes automated `post_save` signals with graceful Celery / direct dispatch via `_safe_delay`:

| Sender Model | Trigger Condition | Notification Type | Recipient | Description |
| :--- | :--- | :--- | :--- | :--- |
| **`CommissionRule`** | `scope == "agent"` and `agent` is set | `agent_commission_rule_updated` | Assigned Agent | Notifies the agent when an admin assigns or updates their custom commission rule (rate % or fixed amount). |
| **`CommissionDeal`** | Deal status changes | `deal_status_updated` | Deal Agent | Notifies agent on deal approval, payout scheduling, or deal completion. |
| **`AgentPayout`** | Payout status is `completed` | `agent_payout_completed` | Recipient Agent | Notifies agent with amount, payment method, and transaction reference (UTR), creating both push and in-app bell notifications. |
