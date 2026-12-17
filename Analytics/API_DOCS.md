# 📊 Analytics & Dashboards App — API Documentation

Welcome to the **CityNest Analytics & Dashboards** backend API documentation. This app aggregates real-time platform metrics, role-specific dashboard metrics (Admin, Owner, Buyer, Agent, Builder), executive revenue trend charts, city-level performance rankings, live CSV reports export, daily aggregate caching, and automated notifications/signals.

---

## 📌 Base URL
`/api/analytics/`

All endpoints require JWT Bearer Authentication (`Authorization: Bearer <access_token>`).

---

## 🛠️ Endpoints Overview

| Method | Endpoint | Allowed Roles | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/analytics/admin/dashboard/` | `ADMIN` | Top 6 KPI summary cards, revenue distribution, property donut breakdown, and recent transactions ledger |
| `GET` | `/api/analytics/admin/revenue-charts/?months=6` | `ADMIN` | Monthly multi-stream revenue breakdown (Subscriptions, Commissions, Ads, VAS) |
| `GET` | `/api/analytics/admin/city-performance/` | `ADMIN` | City-level listing volume, active leads, and rankings |
| `GET` | `/api/analytics/admin/export/<report_type>/` | `ADMIN` | Live CSV reports (`listings`, `users`, `deals`, `leads`) |
| `GET` | `/api/analytics/owner/dashboard/` | `OWNER`, `ADMIN` | Owner active listings, views, lead enquiries, shortlists count, contact reveals |
| `GET` | `/api/analytics/buyer/dashboard/` | `BUYER`, `ADMIN` | Buyer properties viewed, enquiries, shortlists, contact reveal credits balance |
| `GET` | `/api/analytics/agent/dashboard/` | `CITY_NEST_AGENT`, `AGENT_BROKER`, `ADMIN` | Assigned properties, views, inspections, closed deals, commission earnings |
| `GET` | `/api/analytics/builder/dashboard/` | `BUILDER`, `ADMIN` | Projects breakdown (active/pending/draft), unit inventory (available/sold), leads |

---

## 📖 Endpoint Details & Payloads

### 1. Admin Executive Dashboard Overview
- **Endpoint:** `GET /api/analytics/admin/dashboard/`
- **Access:** `ADMIN` only
- **Response `200 OK`:**
```json
{
  "active_listings": 248,
  "total_listings": 310,
  "new_enquiries": 18,
  "total_enquiries": 420,
  "total_monthly_revenue": 146500.0,
  "formatted_monthly_revenue": "₹1.46 L",
  "revenue_breakdown": {
    "subscriptions": 45000.0,
    "featured_ads": 30000.0,
    "premium_listings": 18000.0,
    "vas_services": 2500.0,
    "commissions": 51000.0
  },
  "active_agents": 12,
  "conversion_rate_percentage": 5.8,
  "property_distribution": {
    "Apartment": 140,
    "Villa": 65,
    "Plot": 32,
    "Commercial": 11
  },
  "recent_transactions": [
    {
      "deal_code": "COM0101260001",
      "property": "Luxury 3BHK Villa in Patia",
      "type": "Commission",
      "price": "₹85.00 L",
      "amount": 51000.0,
      "formatted_amount": "₹51.0 K",
      "date": "Sep 09, 2026",
      "status": "Approved"
    }
  ]
}
```

---

### 2. Admin Monthly Revenue Charts
- **Endpoint:** `GET /api/analytics/admin/revenue-charts/?months=6`
- **Access:** `ADMIN` only
- **Query Params:** `months` (default: `6`)
- **Response `200 OK`:**
```json
[
  {
    "month": "Apr 2026",
    "subscriptions": 32000.0,
    "featured_ads": 10000.0,
    "vas_services": 1500.0,
    "commissions": 35000.0,
    "total": 78500.0
  },
  {
    "month": "Sep 2026",
    "subscriptions": 45000.0,
    "featured_ads": 30000.0,
    "vas_services": 2500.0,
    "commissions": 51000.0,
    "total": 128500.0
  }
]
```

---

### 3. City & Locality-Level Performance
- **Endpoint:** `GET /api/analytics/admin/city-performance/`
- **Access:** `ADMIN` only
- **Query Parameters:**
  - `?city=Bhubaneswar` (Optional): Filter performance specifically for a city and its localities.
  - `?view=localities` (Optional): Return flattened locality list for the filtered city.
- **Response `200 OK`:**
```json
[
  {
    "name": "Bhubaneswar",
    "city": "Bhubaneswar",
    "listings_count": 185,
    "count": 185,
    "pct": 100,
    "active_leads": 94,
    "total_volume_inr": 154000000.0,
    "formatted_volume": "₹15.40 Cr",
    "avg_price_inr": 8324324.0,
    "formatted_avg_price": "₹83.24 L",
    "total_localities_count": 3,
    "localities_count": 3,
    "localities": [
      {
        "name": "Patia",
        "locality": "Patia",
        "listings_count": 82,
        "count": 82,
        "active_leads": 46,
        "total_volume_inr": 72000000.0,
        "formatted_volume": "₹7.20 Cr",
        "avg_price_inr": 8780487.0,
        "formatted_avg_price": "₹87.80 L",
        "share_pct": 44.3,
        "pct": 44.3
      },
      {
        "name": "Nayapalli",
        "locality": "Nayapalli",
        "listings_count": 58,
        "count": 58,
        "active_leads": 32,
        "total_volume_inr": 51000000.0,
        "formatted_volume": "₹5.10 Cr",
        "avg_price_inr": 8793103.0,
        "formatted_avg_price": "₹87.93 L",
        "share_pct": 31.4,
        "pct": 31.4
      }
    ]
  }
]
```

---

### 4. Live CSV Report Export
- **Endpoint:** `GET /api/analytics/admin/export/<report_type>/`
- **Supported Report Types:**
  - `listings`: Listing ID, Title, Type, City, Locality, Price, Status, Created At
  - `users`: User ID, Name, Mobile, Email, Role, Is Active, Registered At
  - `deals`: Deal ID, Agent, Property, Deal Value, Agent Payout, Platform Revenue, Status, Date
  - `leads`: Lead ID, Listing ID, Applicant, Mobile, Email, Status, Created At
- **Response:** `200 OK` with `Content-Type: text/csv` and filename attachment header.

---

### 5. Role-Specific Dashboards

#### Owner Dashboard (`GET /api/analytics/owner/dashboard/`)
```json
{
  "active_listings": 4,
  "total_views": 416,
  "total_enquiries": 7,
  "contact_reveals": 3,
  "shortlists_count": 12,
  "subscription_usage_percentage": 24.0,
  "recent_enquiries": [
    {
      "id": 1,
      "property": "LST0909260001",
      "buyer": "Verified Buyer",
      "buyer_contact": "9000000003",
      "date": "Sep 09, 2026",
      "status": "New"
    }
  ]
}
```

#### Buyer Dashboard (`GET /api/analytics/buyer/dashboard/`)
```json
{
  "properties_viewed": 142,
  "enquiries_made": 3,
  "shortlisted_count": 5,
  "contact_credits_used": 3,
  "contact_credits_remaining": 7,
  "current_plan_name": "Premium Buyer Pass",
  "recent_enquiries": [...]
}
```

#### Agent Dashboards (`GET /api/analytics/agent/dashboard/`)
Supports smart role detection based on user JWT token:
- Users with role `CITY_NEST_AGENT` receive the **CityNest Field Agent** response schema.
- Users with role `BUILDER_AGENT` (or `AGENT`) receive the **Third-Party Broker / Builder Agent** response schema.
- Dedicated alias routes are also available:
  - `GET /api/analytics/city-nest-agent/dashboard/`
  - `GET /api/analytics/builder-agent/dashboard/`

##### 1. CityNest Field Agent (`CITY_NEST_AGENT`):
```json
{
  "agent_type": "CITY_NEST_AGENT",
  "role_display": "CityNest Field Agent",
  "agent_id": "CNA0809260001",
  "agent_name": "Field Agent",
  "verification_banner": {
    "show_banner": false,
    "type": "VERIFIED",
    "color": "success",
    "title": "Account verified",
    "message": "Your account is verified."
  },
  "total_assigned_listings": 12,
  "active_assigned_listings": 10,
  "pending_verifications": 2,
  "completed_verifications": 10,
  "assigned_inspections": 6,
  "completed_inspections": 4,
  "pending_inspections": 2,
  "today_inspections": 1,
  "deals_closed": 4,
  "total_commission_earned": 285000.0,
  "formatted_commission_earned": "₹2.85 L",
  "pending_payout": 45000.0,
  "formatted_pending_payout": "₹45.0 K",
  "paid_payout": 240000.0,
  "formatted_paid_payout": "₹2.40 L",
  "performance_chart": [
    {"period": "Week 1", "inspections": 2, "verifications": 2},
    {"period": "Week 2", "inspections": 1, "verifications": 3},
    {"period": "Week 3", "inspections": 2, "verifications": 3},
    {"period": "Week 4", "inspections": 1, "verifications": 2}
  ],
  "total_listings": 12,
  "active_listings": 10,
  "total_views": 1020,
  "contact_reveals": 144
}
```

##### 2. Third-Party Broker / Builder Agent (`BUILDER_AGENT`):
*(Note: `total_commission_earned` is omitted since brokers do not receive internal platform payouts. They track `total_sales_volume` and `deals_closed`.)*
```json
{
  "agent_type": "BUILDER_AGENT",
  "role_display": "Third-Party Broker / Builder Agent",
  "agent_id": "BA1809260011",
  "agent_name": "Builder Agent User",
  "agency_name": "Apex Realty Partners",
  "verification_banner": {
    "show_banner": false,
    "type": "ACTIVE",
    "color": "success",
    "title": "Verified & Active",
    "message": "Your profile is verified and your subscription plan is active."
  },
  "total_listings": 12,
  "active_listings": 10,
  "pending_approval_listings": 1,
  "featured_listings": 3,
  "sold_or_rented_listings": 1,
  "total_views": 1020,
  "total_enquiries": 48,
  "unread_enquiries": 6,
  "contact_reveals": 32,
  "deals_closed": 4,
  "total_sales_volume": 25000000.0,
  "formatted_sales_volume": "₹2.50 Cr",
  "assigned_inspections": 0,
  "subscription": {
    "plan_name": "Agent Pro Monthly",
    "status": "ACTIVE",
    "days_remaining": 22,
    "listings_quota_total": 25,
    "listings_quota_used": 12,
    "listings_quota_remaining": 13,
    "contact_credits_remaining": 18
  },
  "performance_chart": [
    {"period": "Week 1", "views": 210, "enquiries": 10},
    {"period": "Week 2", "views": 290, "enquiries": 14},
    {"period": "Week 3", "views": 240, "enquiries": 11},
    {"period": "Week 4", "views": 280, "enquiries": 13}
  ]
}
```

#### Builder Dashboard (`GET /api/analytics/builder/dashboard/`)
```json
{
  "total_projects": 3,
  "active_projects": 2,
  "pending_approval_projects": 1,
  "draft_projects": 0,
  "total_units": 450,
  "active_units": 290,
  "unit_inventory": {
    "available": 290,
    "booked": 48,
    "sold": 112
  },
  "total_enquiries": 54,
  "total_revenue": 25500000.0,
  "formatted_revenue": "₹2.55 Cr",
  "conversion_rate_percentage": 8.4,
  "performance_chart": [...]
}
```

---

## ⚡ Signals & Notifications

- **Model:** `DailyAnalyticsSnapshot`
- **Signal:** `post_save` on `DailyAnalyticsSnapshot` triggers an executive digest notification to all active Admins (`ADMIN` role).
- **Celery & Fallback:** Checked via `_is_redis_available()` socket check (50ms timeout) before async execution; gracefully executes synchronously if Redis is offline without blocking requests.



---

## 📈 Property Price Insights API (4-Card Market Analytics)

Public consumer and investor analytics dashboard providing city-level property price trends, median asking rates, government SRO deed transactions, and micromarket comparisons.

### Endpoint: `GET /api/analytics/price-insights/`
- **Access:** Public (`AllowAny` — no token required)
- **Query Parameters:**
  - `city` *(optional, string)*: City name (e.g. `Bhubaneswar`, `Cuttack`, `Puri`, `Rourkela`). Default: `Bhubaneswar`.
  - `force_refresh` *(optional, boolean)*: Set to `true` to bypass cache and recalculate.
- **Cache Policy:** Responses are cached in Redis / LocMem for 1 hour (`timeout=3600`).
- **Response `200 OK`:**
```json
{
  "city": "Bhubaneswar",
  "state": "Odisha",
  "available_cities": [
    "Bhubaneswar",
    "Cuttack",
    "Puri",
    "Rourkela",
    "Berhampur",
    "Sambalpur",
    "Balasore",
    "Bhadrak",
    "Jharsuguda"
  ],
  "last_updated": "2026-10-31T05:29:21.364005Z",
  "card_1_price_trend": {
    "headline": "Bhubaneswar's average asking price is rising quarter-on-quarter.",
    "city": "Bhubaneswar",
    "history": [
      { "period": "Jun 2025", "rate": 8430 },
      { "period": "Sep 2025", "rate": 8930 },
      { "period": "Dec 2025", "rate": 9430 },
      { "period": "Mar 2026", "rate": 9980 }
    ]
  },
  "card_2_asking_price": {
    "headline": "Bhubaneswar has 6,007 listings on marketplaces with median price of ₹7.9K/sq.ft..",
    "total_listings": 6007,
    "median_price_per_sqft": 7900.0,
    "formatted_median_price": "₹7.9K/sq.ft.",
    "distribution": [
      { "range": "< 5K", "percentage": 8, "count": 1 },
      { "range": "5K - 7K", "percentage": 28, "count": 4 },
      { "range": "7K - 9K", "percentage": 44, "count": 6 },
      { "range": "9K - 11K", "percentage": 14, "count": 2 },
      { "range": "> 11K", "percentage": 6, "count": 1 }
    ]
  },
  "card_3_govt_registrations": {
    "headline": "5,842 sales transactions registered in Bhubaneswar from Jul 25 to Jun 26 at avg. rate of ₹5,370/sq.ft.",
    "period_label": "Jul 25 to Jun 26",
    "sales_transactions": 5842,
    "formatted_sales_transactions": "5,842",
    "gross_sales_value_cr": 3294.01,
    "formatted_gross_sales_value": "₹ 3,294 Cr",
    "registered_rate_per_sqft": 5370.0,
    "formatted_registered_rate": "₹ 5,370 / Sq. Ft."
  },
  "card_4_micromarkets": {
    "headline": "Bhubaneswar avg. price is ₹6.8 K/Sq.Ft.",
    "city": "Bhubaneswar",
    "items": [
      {
        "name": "Jaydev Vihar",
        "slug": "bhubaneswar-jaydev-vihar",
        "search_url": "/properties/?city=bhubaneswar&locality=bhubaneswar-jaydev-vihar",
        "active_listings_count": 0,
        "price_per_sqft": 8100.0,
        "formatted_price": "₹ 8,100",
        "bar_percentage": 100
      },
      {
        "name": "Patia",
        "slug": "bhubaneswar-patia",
        "search_url": "/properties/?city=bhubaneswar&locality=bhubaneswar-patia",
        "active_listings_count": 0,
        "price_per_sqft": 7200.0,
        "formatted_price": "₹ 7,200",
        "bar_percentage": 89
      },
      {
        "name": "Chandrasekharpur",
        "slug": "bhubaneswar-chandrasekharpur",
        "search_url": "/properties/?city=bhubaneswar&locality=bhubaneswar-chandrasekharpur",
        "active_listings_count": 0,
        "price_per_sqft": 6850.0,
        "formatted_price": "₹ 6,850",
        "bar_percentage": 85
      },
      {
        "name": "Khandagiri",
        "slug": "bhubaneswar-khandagiri",
        "search_url": "/properties/?city=bhubaneswar&locality=bhubaneswar-khandagiri",
        "active_listings_count": 0,
        "price_per_sqft": 5600.0,
        "formatted_price": "₹ 5,600",
        "bar_percentage": 69
      }
    ]
  }
}
```
