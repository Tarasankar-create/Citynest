# CityNest Smart Chatbot API Documentation

The **Chatbot** app provides an intelligent conversational assistant tailored for **ALL user roles** across CityNest:
1. **Buyers & Tenants (`BUYER`)**: Property & project search, home loan EMI calculator, site visit bookings, and locality price trends.
2. **Property Owners (`OWNER`)**: Checking ad approval & live status, reviewing buyer enquiries received, step-by-step posting guide, Show on Top boost & Verified Tag benefits.
3. **Builders & Developers (`BUILDER`)**: Checking project moderation status, tracking developer leads, RERA verification guide, inventory management, and Co-Broking partnerships.
4. **Builder Agents / Independent Agents (`BUILDER_AGENT`)**: Viewing assigned buyer site visits, field inspection & GPS check-in protocol, commission payouts, and co-broking project listings.
5. **Service Providers (`SERVICE_PROVIDER`)**: Client service bookings, Venue & Mandap setup (shifting hours, dining capacity, lawns), hourly/project pricing updates, and Verified Provider badge.
6. **Platform FAQs & Guidelines**: Instant 24/7 answers for plans, KYC, and safety.
7. **Optional Gemini / LLM Fallback**: If `GEMINI_API_KEY` is configured, enables generative answers with zero-failure fallback to the built-in deterministic engine.

---

## Base URL
`/api/chatbot/`

---

## Role-Aware Operation
The chatbot automatically adapts its greeting, menu categories, quick action chips, and responses to the active user role:
* **Authenticated Requests**: Auto-detected from `request.user.role`.
* **Explicit Query Parameter**: Pass `?role=OWNER`, `?role=BUILDER`, `?role=BUILDER_AGENT`, or `?role=SERVICE_PROVIDER` on `GET /api/chatbot/config/`.
* **Message Context**: Pass `"context": {"role": "BUILDER"}` on `POST /api/chatbot/message/`.

---

## Endpoints

### 1. Get Chatbot Configuration & Prompt Chips
Returns welcome greetings, default action chips, quick categories, and a unique `session_id` tailored for the specified role.

* **Method**: `GET`
* **URL**: `/api/chatbot/config/`
* **Query Parameters**:
  * `session_id` (optional, string): If provided, reuses existing session; otherwise creates a new one.
  * `role` (optional, string): `BUYER`, `OWNER`, `BUILDER`, `BUILDER_AGENT`, `SERVICE_PROVIDER`.

#### Response (200 OK)
```json
{
  "status": "success",
  "session_id": "chat_0788812c3f8e404b",
  "greeting": "Hello! 👋 I'm **NestBot**, your CityNest real estate assistant...",
  "categories": [
    {
      "id": "property_search",
      "title": "Search Properties",
      "icon": "building",
      "description": "Find verified apartments, villas, and commercial spaces",
      "action": "search_properties",
      "sample_query": "3 BHK apartments in Patia under 80 Lakhs"
    },
    {
      "id": "site_visit",
      "title": "Book Site Visit",
      "icon": "calendar",
      "description": "Schedule a site inspection with a CityNest agent",
      "action": "book_visit",
      "sample_query": "Book site inspection for LST101"
    },
    {
      "id": "price_trends",
      "title": "Rates & Trends",
      "icon": "trending-up",
      "description": "Locality property rates and market growth in Bhubaneswar",
      "action": "check_trends",
      "sample_query": "What is the average price per sq.ft in Nayapalli?"
    },
    {
      "id": "services",
      "title": "Home Services & Venues",
      "icon": "tool",
      "description": "Book electricians, painters, decorators, and Mandaps",
      "action": "search_services",
      "sample_query": "Find verified painters and electricians"
    },
    {
      "id": "loan_calculator",
      "title": "Home Loan EMI",
      "icon": "calculator",
      "description": "Instant EMI calculator and bank interest rates",
      "action": "calc_emi",
      "sample_query": "Calculate EMI for 60 Lakhs for 20 years"
    },
    {
      "id": "faq",
      "title": "FAQs & Support",
      "icon": "help-circle",
      "description": "How to post ads, subscription plans, and RERA rules",
      "action": "faq",
      "sample_query": "How do I list my property on CityNest?"
    }
  ],
  "quick_replies": [
    {"label": "🔍 3 BHK in Patia", "action": "search_properties", "payload": {"query": "3 BHK in Patia"}},
    {"label": "📊 Locality Price Trends", "action": "check_trends", "payload": {"locality": "Patia"}},
    {"label": "💰 Calculate Loan EMI", "action": "calc_emi", "payload": {}},
    {"label": "🛠️ Find Home Services", "action": "search_services", "payload": {}},
    {"label": "📰 Latest News", "action": "latest_news", "payload": {}}
  ]
}
```

---

### 2. Send Message to Chatbot
Processes user input or chip click, dispatches intent, records chat history, and returns rich payload data.

* **Method**: `POST`
* **URL**: `/api/chatbot/message/`
* **Headers**: `Content-Type: application/json`

#### Request Body
```json
{
  "message": "Find 3 BHK flats in Patia under 80 Lakhs",
  "session_id": "chat_0788812c3f8e404b",
  "context": {
    "current_page": "/listings",
    "listing_id": "LST2407260001"
  },
  "action": "",
  "action_payload": {}
}
```

#### Response (200 OK)
```json
{
  "status": "success",
  "session_id": "chat_0788812c3f8e404b",
  "reply": "I found 3 verified properties matching your requirements:",
  "intent": "property_search",
  "data": {
    "properties": [
      {
        "id": "LST2407260001",
        "type": "property",
        "title": "3 BHK Luxury Apartment in Patia",
        "subtitle": "3 BHK Flat for Sale",
        "price": "₹75 Lakh",
        "raw_price": 7500000.0,
        "location": "Patia, Bhubaneswar",
        "badge": "Verified",
        "image_url": "/media/properties/images/patia_flat.jpg",
        "url": "/property/LST2407260001"
      }
    ]
  },
  "quick_replies": [
    {
      "label": "Book Site Visit for 3 BHK Luxury...",
      "action": "book_visit",
      "payload": {"id": "LST2407260001"}
    },
    {
      "label": "Calculate Home Loan EMI",
      "action": "calc_emi",
      "payload": {"price": 7500000.0}
    }
  ]
}
```

---

### 3. Direct Lead / Site Visit Submission
Creates an `Enquiry` in the CRM and optionally reserves an `InspectionSlot`.

* **Method**: `POST`
* **URL**: `/api/chatbot/lead/`
* **Headers**: `Content-Type: application/json`

#### Request Body
```json
{
  "name": "Subhashree Mohanty",
  "mobile": "9876543210",
  "email": "subha@example.com",
  "listing_id": "LST2407260001",
  "enquiry_type": "VISIT",
  "message": "Interested in visiting this weekend",
  "session_id": "chat_0788812c3f8e404b"
}
```

#### Response (201 Created)
```json
{
  "status": "success",
  "success": true,
  "enquiry_id": 42,
  "inspection_id": 15,
  "reply": "Thank you, Subhashree Mohanty! 🎉 Your site visit request (Ref: #ENQ-42) has been scheduled. Our property coordinator will call you at 9876543210 to confirm the timings.",
  "quick_replies": [
    {"label": "Calculate Home Loan EMI", "action": "calc_emi", "payload": {}},
    {"label": "Search More Properties", "action": "search_properties", "payload": {}}
  ]
}
```

---

### 4. Get Conversation Transcript / History
Fetches message log for a session so the user's chat is preserved when reloading or switching pages.

* **Method**: `GET`
* **URL**: `/api/chatbot/history/<session_id>/`
* **Query Parameters**:
  * `limit` (optional, integer, default: 50, max: 100): Window of recent messages to return.
* **Authorization Rules**:
  * **Anonymous Sessions**: Accessible by any client with the `session_id`.
  * **User-Registered Sessions**: Only accessible by the session owner (`request.user`) or administrators (`role="ADMIN"` / `is_staff`). Unauthenticated requests receive `401 Unauthorized`; non-owner users receive `403 Forbidden`.

#### Response (200 OK)
```json
{
  "status": "success",
  "session": {
    "session_id": "chat_0788812c3f8e404b",
    "visitor_name": "Subhashree Mohanty",
    "visitor_phone": "9876543210",
    "visitor_email": "subha@example.com",
    "context_data": {"listing_id": "LST2407260001"},
    "is_active": true,
    "created_at": "2026-10-15T10:15:00Z",
    "updated_at": "2026-10-15T10:16:30Z",
    "messages": [
      {
        "id": 1,
        "sender": "user",
        "text": "Find 3 BHK in Patia",
        "intent": "",
        "created_at": "2026-10-15T10:15:02Z"
      },
      {
        "id": 2,
        "sender": "bot",
        "text": "I found 3 verified properties matching your requirements:",
        "intent": "property_search",
        "payload": {"data": {"properties": [...]}, "quick_replies": [...]},
        "created_at": "2026-10-15T10:15:03Z"
      }
    ]
  }
}
```

---

### 5. Submit Message Feedback (Thumbs Up / Down)
Allows visitors and users to submit quality ratings and notes on bot responses.

* **Method**: `POST`
* **URL**: `/api/chatbot/feedback/`
* **Request Body**:
```json
{
  "message_id": 2,
  "is_helpful": true,
  "feedback_notes": "Great recommendation for Patia apartments!"
}
```

#### Response (200 OK)
```json
{
  "status": "success",
  "message": "Thank you for your feedback!",
  "message_id": 2,
  "is_helpful": true
}
```

---

### 6. Conclude / Close Chat Session
Allows the user to explicitly end or archive an active conversation.

* **Method**: `POST`
* **URL**: `/api/chatbot/session/<session_id>/close/`
* **Authorization Rules**: Anonymous sessions can be closed freely; registered user sessions require authentication by the session owner or admin.

#### Response (200 OK)
```json
{
  "status": "success",
  "message": "Chat session closed successfully.",
  "session_id": "chat_0788812c3f8e404b",
  "is_active": false
}
```

---

## Intent Types Supported

| Intent Name | Trigger Keywords / Actions | Returns Data |
| :--- | :--- | :--- |
| `property_search` | "3 bhk in patia", "flats under 80 lakhs", "villa for sale", "shops for rent" | Property cards, builder projects, prices, links |
| `site_visit` / `lead_capture` | "book visit", "schedule site visit", "call me at 9876543210", "contact owner" | Generates `Enquiry` and `InspectionSlot` |
| `price_trends` | "rates in patia", "price per sqft in nayapalli", "market growth in bhubaneswar" | `LocalityPriceTrend`, `CityMarketOverview` stats |
| `news` | "latest real estate news", "metro construction news", "market updates" | Top `NewsArticle` cards and links |
| `service_booking` | "electrician", "painter", "mandap", "banquet hall", "interior designer", "plumber" | Verified `ServiceProviderProfile` cards with ratings & prices |
| `loan_calculator` | "calculate emi for 50 lakhs for 20 years", "interest rates" | Monthly EMI, total interest, bank partner rate comparisons |
| `faq` | "how do i list property", "subscription plans", "what is rera", "documents required" | Curated knowledge base guides |
| `greeting` | "hi", "hello", "hey", "help" | Welcome prompt + categories |
| `ai_assisted` / `general` | Free-form complex queries | LLM output (if `GEMINI_API_KEY` set) or smart guidance |

## Rate Limiting & Throttling
To protect platform resources and prevent spam, endpoints are throttled via Django REST Framework scoped throttling:
* **Message Endpoint (`POST /api/chatbot/message/`)**: Rate limited to **60 requests / minute** (`chatbot_message`).
* **Lead Endpoint (`POST /api/chatbot/lead/`)**: Rate limited to **10 requests / minute** (`chatbot_lead`).

---

## Multi-Turn Search Memory (Criteria Chaining)
The chatbot preserves search filters across conversational turns within the same `session_id`:
* **Turn 1**: *"I am looking for a 3 BHK in Patia"* -> Stores `{"locality": "Patia", "bhk": "3"}`.
* **Turn 2**: *"Under 80 lakhs"* -> Automatically retains `locality` and `bhk` while adding `"max_price": 8000000.0`.
* **Turn 3**: *"Reset filters"* or *"Start over"* -> Clears active search memory to start fresh.

---

## Mobile Validation & Duplicate Lead Protection
1. **10-Digit Indian Mobile Validation**:
   * Strips spaces, formatting, and `+91` country code.
   * Enforces Indian mobile regex pattern: `^[6-9]\d{9}$`.
   * Returns a clean validation message if invalid.
2. **30-Minute Deduplication**:
   * If a visitor submits an inquiry for the same property using the same phone number within 30 minutes, CityNest returns the existing inquiry confirmation (with `#ENQ-...` reference) without duplicating records in the database.
   * Returns `"duplicate": true` in response payload.

---

## Maintenance & Housekeeping
To prevent database bloat from abandoned anonymous visitor chats:
```bash
# Prune empty/abandoned anonymous chat sessions older than 30 days
python manage.py prune_chat_sessions --days 30

# Preview candidates without deleting
python manage.py prune_chat_sessions --days 30 --dry-run

# Prune all anonymous sessions older than 30 days (even if user messages exist)
python manage.py prune_chat_sessions --days 30 --all-anonymous
```

---

## Admin Panel Management
Chat sessions and individual conversation logs are accessible to administrators at `/admin/Chatbot/chatsession/` and `/admin/Chatbot/chatmessage/`, allowing real-time inspection of captured leads and visitor inquiries.
