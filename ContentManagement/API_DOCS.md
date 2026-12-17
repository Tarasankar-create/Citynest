# Content Management Admin API Documentation

## Base URL
`/api/content/admin/`

---

## 1. News Articles Management (Streamlined CRUD)

The News Article system is streamlined to focus on 3 core fields:
1. **`title`**: The headline of the news story.
2. **`description`**: Summary or description of the news.
3. **`news_link`**: Web link / source URL (also accepts `link`, `url`, `newsLink`).

---

### A. List News Articles (Admin)
- **Endpoint**: `GET /api/content/admin/articles/`
- **Query Parameters**:
  - `search` (optional): Case-insensitive search on title, description, or news_link.
  - `status` (optional): Filter by `all`, `published`, or `draft`.
- **Response** `200 OK`:
```json
{
  "summary": {
    "total_articles": 9,
    "totalArticles": 9,
    "published_articles": 9,
    "publishedArticles": 9,
    "total_views": 77195,
    "totalViews": 77195
  },
  "count": 9,
  "results": [
    {
      "id": 1,
      "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
      "description": "State government clears additional funding for the Trishulia-Airport corridor with expected completion by late 2027.",
      "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
      "link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
      "source_name": "Times of India",
      "domain": "timesofindia.indiatimes.com",
      "slug": "bhubaneswar-metro-phase-1-construction-accelerates",
      "status": "published",
      "is_published": true,
      "published_at": "2026-10-14T11:40:00Z",
      "created_at": "2026-10-14T11:40:00Z",
      "updated_at": "2026-10-14T11:40:00Z",
      "views_count": 4820
    }
  ]
}
```

---

### B. Create News Article
- **Endpoint**: `POST /api/content/admin/articles/`
- **Headers**: `Content-Type: application/json`
- **Payload**:
```json
{
  "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
  "description": "State government clears additional funding for the Trishulia-Airport corridor with expected completion by late 2027.",
  "news_link": "timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1"
}
```
*(Accepts `link`, `url`, or `newsLink` as aliases. If `https://` is omitted, the API automatically prepends it!)*.
- **Response** `201 Created`:
```json
{
  "id": 10,
  "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
  "description": "State government clears additional funding for the Trishulia-Airport corridor with expected completion by late 2027.",
  "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
  "link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
  "source_name": "Times of India",
  "domain": "timesofindia.indiatimes.com",
  "slug": "bhubaneswar-metro-phase-1-construction-accelerates",
  "status": "published",
  "is_published": true,
  "published_at": "2026-10-14T11:45:00Z",
  "created_at": "2026-10-14T11:45:00Z",
  "updated_at": "2026-10-14T11:45:00Z",
  "views_count": 0
}
```

*Note: Automatically broadcasts in-app and push notifications to active platform users prefixed with bold `**NEWS**`: `**NEWS**: <Title>`.*

---

### C. Get News Article Detail (Admin)
- **Endpoint**: `GET /api/content/admin/articles/<id_or_slug>/`
- **Response** `200 OK`: Returns article object with `title`, `description`, `news_link`, `source_name`, and `domain`.

---

### D. Edit / Update News Article (PUT / PATCH)
- **Endpoint**: 
  - `PUT /api/content/admin/articles/<id_or_slug>/` (Full update)
  - `PATCH /api/content/admin/articles/<id_or_slug>/` (Partial update)
- **Payload**:
```json
{
  "title": "Bhubaneswar Metro Phase 1 - Updated Timeline",
  "description": "Commercial operations expected to begin earlier than anticipated.",
  "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1-updated"
}
```
- **Response** `200 OK`: Returns updated article object.

---

### E. Delete News Article
- **Endpoint**: `DELETE /api/content/admin/articles/<id_or_slug>/`
- **Effect**: Permanently deletes the article from the database. It is immediately removed from all public listings and search endpoints.
- **Response** `200 OK`:
```json
{
  "success": true,
  "message": "Article deleted successfully.",
  "deleted_id": 10
}
```

---

## 2. Public User-Facing News Articles

Public endpoints present articles with **title**, then **description**, then **news_link** (clickable link to the source), and **source_name** / **domain** (auto-extracted with 0 image storage overhead):

### A. Public News Listing
- **Endpoint**: `GET /api/content/news/`
- **Query Parameters**:
  - `search` (optional): Searches across title, description, and link.
- **Response** `200 OK`:
```json
{
  "total_count": 10,
  "results": [
    {
      "id": 10,
      "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
      "description": "State government clears additional funding for the Trishulia-Airport corridor with expected completion by late 2027.",
      "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
      "link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
      "source_name": "Times of India",
      "domain": "timesofindia.indiatimes.com",
      "slug": "bhubaneswar-metro-phase-1-construction-accelerates",
      "status": "published",
      "published_at": "2026-10-14T11:45:00Z",
      "created_at": "2026-10-14T11:45:00Z",
      "views_count": 15
    }
  ]
}
```

### B. Public News Detail
- **Endpoint**: `GET /api/content/news/<id_or_slug>/`
- Automatically increments `views_count` on access.
- **Response** `200 OK`:
```json
{
  "id": 10,
  "title": "Bhubaneswar Metro Phase 1 Construction Accelerates",
  "description": "State government clears additional funding for the Trishulia-Airport corridor with expected completion by late 2027.",
  "news_link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
  "link": "https://timesofindia.indiatimes.com/city/bhubaneswar/metro-phase-1",
  "source_name": "Times of India",
  "domain": "timesofindia.indiatimes.com",
  "slug": "bhubaneswar-metro-phase-1-construction-accelerates",
  "status": "published",
  "published_at": "2026-10-14T11:45:00Z",
  "created_at": "2026-10-14T11:45:00Z",
  "views_count": 16,
  "likes_count": 0,
  "comments_count": 0
}
```

---

> [!NOTE]
> Hot Topics administration has been removed from the Admin API to keep Content Management exclusively focused on News Articles.

---

## 3. Banner Campaigns & Priority Queue System (Top 6 Active Slots & Waiting Queue)

CityNest Buyer Home Page displays a horizontal auto-scroll slider strictly limited to **6 active sponsored banners**. All other approved banners enter the **Priority Waiting Queue** and automatically graduate to live slots when active campaigns expire.

### A. Active Home Page Banners (Public Buyer Home Page)
- **Endpoint**: `GET /api/content/banners/active/`
- **Query Parameters**:
  - `placement` (optional, default `HOMEPAGE_HERO`)
  - `city` (optional): Filter by target city or `"All Cities"`.
- **Display Logic**:
  - Caps at maximum **6 banners**.
  - **Slot 1 is always the highest-price advertising plan**.
  - Order: `-is_pinned`, `-display_priority`, `-plan_price`, `activated_at`, `id`.
  - Automatically records impressions for served banners.
- **Response** `200 OK`:
```json
[
  {
    "id": 12,
    "title": "Grand Horizon Luxury Villas",
    "advertiser_name": "Skyline Developers",
    "placement": "HOMEPAGE_HERO",
    "banner_image_url": "http://127.0.0.1:8000/media/content/banners/hero1.jpg",
    "target_url": "https://skylinevillas.com",
    "cta_text": "Explore Project",
    "ad_text": "Ultra-luxury 4BHK villas starting at ₹1.8 Cr in Patia.",
    "target_city": "Bhubaneswar",
    "banner_plan": "GOLD",
    "plan_price": 5000.0,
    "duration_days": 15,
    "queue_status": "ACTIVE",
    "queue_details": {
      "status": "ACTIVE",
      "badge_text": "Live on Home Page (Slot 1)",
      "badge_color": "green",
      "active_slot": 1,
      "max_active_slots": 6,
      "days_remaining": 12,
      "paid_duration_days": 15,
      "formatted_end_date": "14 Oct 2026",
      "message": "Your ad is currently LIVE on the Buyer Home Page in Slot 1! It will run until 14 Oct 2026 (12 days remaining)."
    }
  }
]
```

### B. Track Banner Click & Destination Resolution
- **Endpoint**: `POST /api/content/banners/<id>/click/` or `GET /api/content/banners/<id>/click/`
- **Aliases**: `POST /api/content/ads/<id>/click/`, `/api/banners/<id>/click/`, `/api/ads/<id>/click/`
- **Features**:
  - Atomically increments `clicks_count`.
  - Returns `target_url` (guaranteed non-empty; falls back to `/ads/<id>` if general ad).
  - Returns full public `banner` details.
- **Response** `200 OK`:
```json
{
  "message": "Click tracked successfully.",
  "target_url": "https://skylinevillas.com",
  "targetUrl": "https://skylinevillas.com",
  "banner": {
    "id": 12,
    "title": "Grand Horizon Luxury Villas",
    "adText": "Ultra-luxury 4BHK villas starting at ₹1.8 Cr in Patia.",
    "description": "Experience elevated living with 40+ world class amenities.",
    "bannerImageUrl": "http://127.0.0.1:8000/media/content/banners/hero1.jpg",
    "targetUrl": "https://skylinevillas.com",
    "adDetailUrl": "/ads/12",
    "advertiserName": "Skyline Developers",
    "advertiserPhone": "+919876543210",
    "advertiserEmail": "sales@skyline.com",
    "targetCity": "Bhubaneswar",
    "targetLocality": "Patia",
    "ctaText": "Explore Project",
    "canEnquire": true
  }
}
```

### C. Public Advertisement Detail (Buyer Click & Ad Modal View)
- **Endpoints**:
  - `GET /api/content/banners/<id>/`
  - `GET /api/content/ads/<id>/`
  - `GET /api/banners/<id>/`
  - `GET /api/ads/<id>/`
- **Permissions**: Public (`AllowAny`). No login required for buyers to view ad details.
- **Features**:
  - Solves the *"clicking banner does nothing"* issue: buyers can immediately view full details of what the ad is about.
  - Returns ad copy, full description, high-resolution banner image, additional gallery images, advertiser contact info (click-to-call, mailto), and location.
  - If linked to an internal property listing, builder project, or service provider, includes structured `linked_entity` metadata and deep link.
- **Response** `200 OK`:
```json
{
  "id": 12,
  "title": "Grand Horizon Luxury Villas",
  "advertiser_name": "Skyline Developers",
  "advertiser_email": "sales@skylinedev.com",
  "advertiser_phone": "+919876543210",
  "banner_image_url": "http://127.0.0.1:8000/media/content/banners/hero1.jpg",
  "gallery_images": [
    "http://127.0.0.1:8000/media/content/banners/hero1.jpg",
    "http://127.0.0.1:8000/media/property_requests/villa_plan.jpg"
  ],
  "target_url": "https://skylinevillas.com",
  "ad_detail_url": "/ads/12",
  "cta_text": "Explore Project",
  "ad_text": "Ultra-luxury 4BHK villas starting at ₹1.8 Cr in Patia.",
  "description": "Exclusive gated community with smart home automation, swimming pool, landscape gardens, 24/7 security, and zero brokerage.",
  "target_city": "Bhubaneswar",
  "target_locality": "Patia",
  "can_enquire": true,
  "adDetails": {
    "id": 12,
    "title": "Grand Horizon Luxury Villas",
    "headline": "Ultra-luxury 4BHK villas starting at ₹1.8 Cr in Patia.",
    "description": "Exclusive gated community with smart home automation...",
    "imageUrl": "http://127.0.0.1:8000/media/content/banners/hero1.jpg",
    "galleryImages": [...],
    "advertiser": {
      "name": "Skyline Developers",
      "phone": "+919876543210",
      "email": "sales@skylinedev.com"
    },
    "location": {
      "city": "Bhubaneswar",
      "locality": "Patia"
    },
    "ctaText": "Explore Project",
    "targetUrl": "https://skylinevillas.com",
    "adDetailUrl": "/ads/12",
    "canEnquire": true
  }
}
```

### D. Direct Ad Enquiry & Lead Submission (Buyer to Advertiser)
- **Endpoints**:
  - `POST /api/content/banners/<id>/enquiry/`
  - `POST /api/content/ads/<id>/enquiry/`
  - `POST /api/banners/<id>/enquiry/`
  - `POST /api/ads/<id>/enquiry/`
- **Permissions**: Public (`AllowAny`).
- **Body**:
```json
{
  "name": "Buyer Rajesh Mohanty",
  "mobile": "9876543210",
  "email": "rajesh@example.com",
  "message": "Hi, I am interested in this advertisement. Please share pricing and brochure."
}
```
- **Actions**:
  1. Atomically logs interaction / click on the banner.
  2. Creates official `Enquiry` record tagged with `listing_id="AD-<id>"`.
  3. Dispatches immediate `InAppNotification` (`LEAD`) to the advertiser user with submitter details and message.
- **Response** `201 Created`:
```json
{
  "success": true,
  "message": "Enquiry submitted successfully. The advertiser has been notified.",
  "enquiry_id": 482,
  "advertiser": {
    "name": "Skyline Developers",
    "phone": "+919876543210",
    "email": "sales@skylinedev.com"
  }
}
```

### E. Advertiser & Admin Banner Dashboard (View & Click Counts)
- **Admin Endpoints**:
  - `GET /api/content/admin/banners/` (sees all campaigns + overall KPIs)
  - `GET /api/content/admin/banners/<id>/` (single campaign detail with views, clicks, CTR)
- **Advertiser (User who posted the ad) Endpoints**:
  - `GET /api/content/banners/my/` or `GET /api/content/banners/my-banners/` (filtered to advertiser's own campaigns)
  - `GET /api/content/banners/<id>/` (advertiser's single ad detail with full analytics)
  - `GET /api/listings/property-requests/` (advertiser's Advertise with Us requests with top-level and nested views/clicks)
- **Metrics returned per ad for both Admin and Advertiser**:
  - `views_count` / `viewsCount` / `views` (Total times buyers viewed the banner)
  - `clicks_count` / `clicksCount` / `clicks` (Total times buyers clicked the banner)
  - `ctr` / `ctr_percent` / `ctrPercent` (Click-Through Rate %, e.g., `6.0` and `"6.00%"`)
  - `enquiries_count` / `enquiriesCount` (Total leads/enquiries generated by this ad)
  - `summary` / `kpis` KPI totals: `total_views`, `totalViews`, `total_clicks`, `totalClicks`, `overall_ctr`, `overallCtr`
  - Real-time `queue_details` on every card.

#### Analytics JSON on Ad Card Example:
```json
{
  "id": 18,
  "title": "Greenfield Plots Phase 2",
  "queue_status": "ACTIVE",
  "views_count": 1420,
  "viewsCount": 1420,
  "clicks_count": 86,
  "clicksCount": 86,
  "ctr": 6.06,
  "ctrPercent": "6.06%",
  "enquiries_count": 12,
  "enquiriesCount": 12,
  "duration_days": 30,
  "plan_price": 4999.0,
  "queue_details": {
    "status": "ACTIVE",
    "badge_text": "Live on Home Page (Slot 2 of 6)",
    "badge_color": "emerald"
  }
}
```
```json
{
  "id": 18,
  "title": "Greenfield Plots Phase 2",
  "queue_status": "QUEUED",
  "duration_days": 7,
  "plan_price": 1999.0,
  "queue_details": {
    "status": "QUEUED",
    "badge_text": "In Waiting Queue (#1)",
    "badge_color": "amber",
    "queue_position": 1,
    "total_in_queue": 3,
    "estimated_live_date": "2026-10-02",
    "formatted_estimated_live_date": "02 Oct 2026",
    "days_until_live": 3,
    "paid_duration_days": 7,
    "message": "Your ad is posted and is in the waiting queue (Position #1 of 3). Estimated to go live on 02 Oct 2026 (in 3 days) when a current active ad completes. Your 7-day display countdown has not started yet!"
  }
}
```

### D. Priority Queue & Dynamic Plan Duration Engine
- When an active banner expires (`end_date < today`), it is marked `EXPIRED`.
- The engine identifies vacant slots out of 6 and promotes the highest-plan queued ads (`-is_pinned`, `-display_priority`, `-plan_price`, `queue_joined_at`).
- **Dynamic Plan Duration Countdown**:
  - `start_date` = today
  - `duration_days` = dynamically resolved from user's purchased plan (e.g. 7, 15, 30, 45, 60 days)
  - `end_date` = `today + timedelta(days=duration_days)`
- **Dynamic Go-Live Notification**:
  - Dispatched via In-App Notification and FCM:
    - **Title**: `Your Ad is Now LIVE! 🎉`
    - **Message**: `Congratulations! Your ad '[Title]' is now live on the CityNest Buyer Home Page for the next [N] days (until [Formatted End Date]).`
    - **Action URL**: `/my-ads`

### F. Admin Active Banner Slot Restrictions & Capacity Control
- **Endpoints**:
  - `GET /api/content/admin/banners/slots/` (or `GET /api/listings/admin/lifecycle-config/`)
  - `PATCH /api/content/admin/banners/slots/` (or `PATCH /api/listings/admin/lifecycle-config/`)
- **Business Rule**:
  - **Increase Slots**: Admin can increase slots anytime (e.g. 6 to 8).
  - **Decrease Slots**: Admin can ONLY decrease slots based on empty/unoccupied slots.
  - **Slot Floor**: Cannot decrease slots below the number of currently running active campaigns (e.g. if 4/6 are occupied, minimum allowed slots is 4. If 6/6 are occupied, cannot decrease slots).
  - **Downscale Protection**: If slots are adjusted, previously approved and paid campaigns retain `status = APPROVED` (with `queue_status = QUEUED`), protecting them from demotion to waitlist.
- **Get Slots & Capacity Status Response (`200 OK`)**:
```json
{
  "success": true,
  "max_banner_slots": 6,
  "maxBannerSlots": 6,
  "occupied_slots": 4,
  "occupiedSlots": 4,
  "empty_slots": 2,
  "emptySlots": 2,
  "min_allowed_slots": 4,
  "minAllowedSlots": 4,
  "can_decrease_slots": true,
  "canDecreaseSlots": true,
  "max_decrease_allowed": 2,
  "maxDecreaseAllowed": 2
}
```
- **Error Response When Attempting Prohibited Decrease (`400 Bad Request`)**:
```json
{
  "max_banner_slots": [
    "Cannot decrease slots to 3. Currently, 4 active ad(s) are running (4/6 occupied, 2 empty). You can only decrease slots based on empty slots (minimum allowed slots right now is 4)."
  ]
}
```

---

### G. Calendar Slot Availability & Continuous Booking API
- **Endpoint**: `GET /api/content/banners/calendar-availability/`
- **Aliases**: `GET /api/content/banners/calendar/`, `GET /api/advertise/calendar-availability/`, `GET /api/property-requests/calendar-availability/`
- **Access**: Public / Authenticated
- **Query Parameters**:
  - `month` (optional, 1–12; default: current month)
  - `year` (optional, default: current year)
  - `city` (optional, target city filter e.g. `"Bhubaneswar"`; default: `"All Cities"`)
  - `placement` (optional, default: `"HOMEPAGE_HERO"`)
  - `duration` (optional integer, e.g. `15`; evaluates if continuous multi-day duration can be booked starting from each date)
- **Concurrency & Geo-Targeting Rules**:
  - Campaigns targeting **"All Cities"** consume 1 slot globally across all cities.
  - City-specific campaigns consume 1 slot within their specific `target_city`.
  - A date is available if: `(active_booked_campaigns + active_checkout_holds) < max_slots`.
- **Response (`200 OK`)**:
```json
{
  "year": 2026,
  "month": 11,
  "max_slots": 6,
  "city": "Bhubaneswar",
  "placement": "HOMEPAGE_HERO",
  "duration_checked": 15,
  "availability": {
    "2026-11-20": {
      "active_campaigns": 3,
      "active_holds": 1,
      "total_occupied": 4,
      "available_slots": 2,
      "is_available": true,
      "can_book_continuous_duration": true
    },
    "2026-11-21": {
      "active_campaigns": 5,
      "active_holds": 1,
      "total_occupied": 6,
      "available_slots": 0,
      "is_available": false,
      "can_book_continuous_duration": false
    }
  }
}
```

---

### H. Banner Checkout Hold API (15-Minute Thread-Safe Lock)
- **Endpoints**:
  - `POST /api/content/banners/checkout-hold/` (Acquire hold)
  - `DELETE /api/content/banners/checkout-hold/` (Release hold)
- **Aliases**: `POST/DELETE /api/advertise/checkout-hold/`
- **Access**: Authenticated
- **Purpose**: Temporarily reserves calendar dates while an advertiser completes Razorpay checkout, eliminating double-booking races.
- **Thread Safety**: Governed by an internal mutex lock (`_holds_mutex`) ensuring atomic hold evaluation, reservation, and auto-cleanup of expired entries.
- **Payload (`POST`)**:
```json
{
  "start_date": "2026-11-25",
  "duration_days": 15,
  "city": "Bhubaneswar",
  "placement": "HOMEPAGE_HERO"
}
```
- **Response (`201 Created`)**:
```json
{
  "success": true,
  "message": "Checkout hold acquired for 15 minutes.",
  "hold_id": "chold_a8f921d30",
  "expires_at": "2026-11-17T10:15:00Z",
  "duration_days": 15
}
```
- **Release Payload (`DELETE`)**:
```json
{
  "hold_id": "chold_a8f921d30"
}
```
- **Response (`200 OK`)**:
```json
{
  "success": true,
  "message": "Checkout hold released."
}
```

---

### I. Campaign Completion Performance Analytics & Re-Booking Notification
- **Trigger**: Daily background queue sync (`sync_and_promote_banner_queue` in `queue_services.py`) evaluates campaigns where `end_date < today`.
- **Action**:
  1. Transitions campaign `is_active = False`, `queue_status = "EXPIRED"`.
  2. Dispatches an In-App (`ANALYTICS`) and FCM push notification to the campaign owner:
     - **Title**: `Your Advertisement Campaign has Ended! 📊`
     - **Message**: `Your ad "[Title]" has completed its run! Total Views: {views}, Clicks: {clicks}, CTR: {ctr}%. Book your next calendar slot now to keep your brand visible!`
     - **Action URL**: `/advertise` (or `/api/advertise/plans/`)

---

## 3. Terms & Conditions Management

Admins can manage multiple Terms & Conditions entries (`heading`, `description`, `is_active`, optional `display_order`). Active entries are returned on the public endpoint for all user-facing "Accept Terms & Conditions" flows.

### A. List & Create Terms & Conditions (Admin)
- **Endpoints**:
  - `GET /api/admin/terms-and-conditions/` (alias: `/api/content/admin/terms-and-conditions/`)
  - `POST /api/admin/terms-and-conditions/` (alias: `/api/content/admin/terms-and-conditions/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)
- **Query Parameters (`GET`)**:
  - `search` (optional): Case-insensitive search across `heading` and `description`.
  - `is_active` (optional): `true` or `false`.
  - `status` (optional): `active`, `inactive`, or `all`.
- **Create Payload (`POST`)**:
```json
{
  "heading": "Platform Usage & Eligibility",
  "description": "Users must be at least 18 years old and provide accurate property or identity details.",
  "is_active": true,
  "display_order": 1
}
```

### B. View, Edit & Delete a Term & Condition (Admin)
- **Endpoint**: `GET / PUT / PATCH / DELETE /api/admin/terms-and-conditions/<id>/` (alias: `/api/content/admin/terms-and-conditions/<id>/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)

### C. Toggle Active / Inactive Status (Admin)
- **Endpoint**: `POST / PATCH /api/admin/terms-and-conditions/<id>/toggle-status/` (alias: `/api/content/admin/terms-and-conditions/<id>/toggle-status/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)
- **Behavior**: Flips `is_active` between `true` and `false` (or sets it explicitly if `{"is_active": false}` is sent).

### D. Public Active Terms & Conditions (User Acceptance Flows)
- **Endpoint**: `GET /api/terms-and-conditions/` (alias: `/api/content/terms-and-conditions/`)
- **Permissions**: Public (`AllowAny`)
- **Behavior**: Returns only active (`is_active=true`) Terms & Conditions ordered by `display_order`, `created_at`, `id`.

---

## Property Guidance (Admin Configuration & Public Guides)

### A. List & Create Property Guidance (Admin)
- **Endpoints**:
  - `GET /api/admin/property-guidance/` (alias: `/api/content/admin/property-guidance/`)
  - `POST /api/admin/property-guidance/` (alias: `/api/content/admin/property-guidance/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)
- **Query Parameters (`GET`)**:
  - `search` (optional): Case-insensitive search across `title`, `subtitle`, and `points_heading`.
  - `is_active` (optional): `true` or `false`.
  - `status` (optional): `active`, `inactive`, or `all`.
- **Create Payload (`POST`)**:
  *(Supports `points` as plain strings or structured objects `{text, link_text, link_url, is_active}`; drafts with `is_active: false` can start with `points: []`.)*
```json
{
  "title": "Buying a property",
  "subtitle": "Find a home that fits your needs and your budget",
  "points_heading": "THINGS TO CONSIDER",
  "points": [
    {
      "text": "Set a budget that includes registration, maintenance and other costs.",
      "link_text": "",
      "link_url": "",
      "is_active": true
    },
    {
      "text": "Review ownership documents and approvals with a qualified professional.",
      "link_text": "Document Checklist",
      "link_url": "/property-guidance#documents-checks",
      "is_active": true
    }
  ],
  "display_order": 1,
  "is_active": true
}
```
  *(Note: `slug` auto-generates from `title` and updates automatically when `title` is renamed unless a custom `slug` is set; camelCase aliases `pointsHeading`, `displayOrder`, `isActive`, `linkText`, `linkUrl` are also accepted.)*

### B. View, Edit & Delete a Property Guidance Card (Admin)
- **Endpoint**: `GET / PUT / PATCH / DELETE /api/admin/property-guidance/<id>/` (alias: `/api/content/admin/property-guidance/<id>/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)

### C. Toggle Active / Inactive Status (Admin)
- **Endpoint**: `POST / PATCH /api/admin/property-guidance/<id>/toggle-status/` (alias: `/api/content/admin/property-guidance/<id>/toggle-status/`)
- **Permissions**: Platform Admin (`IsPlatformAdmin`)
- **Behavior**: Flips `is_active` between `true` and `false` (or sets it explicitly if `{"is_active": false}` is sent).

### D. Public Active Property Guidance List
- **Endpoint**: `GET /api/property-guidance/` (alias: `/api/content/property-guidance/`)
- **Permissions**: Public (`AllowAny`)
- **Behavior**: Returns only active (`is_active=true`) Property Guidance cards ordered by `display_order`, `created_at`, `id`, with sequential `guide_number` (`"01"`) and `guide_label` (`"01 / GUIDE"`).



